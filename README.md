# What our fork has, to pick from

This is everything [RobertCorey/GSRecomp](https://github.com/RobertCorey/GSRecomp) 1.1.0 (`c3f0f71`) adds to GSRecomp 0.9.7 (`390f340`), in pieces. Take, change or leave any of it. Claude, an AI, helped write the code, the tests and this list.

"Seen on 0.9.7" means our check for the bug also fails on 0.9.7 itself. For that we built 0.9.7 on ARM Linux with only our test connection added, using the English ROMs. Sizes are added lines without tests.

## Ready on 0.9.7: one commit each

| Fix | Branch | Size | Seen on 0.9.7 |
|---|---|---|---|
| An old savestate no longer removes newer saves | [offer/savestates-keep-newer-saves](https://github.com/RobertCorey/GSRecomp/tree/offer/savestates-keep-newer-saves) | about 310, plus a test | Yes, both games |
| Loading a savestate during unpacking no longer damages the game | [offer/savestate-while-unpacking](https://github.com/RobertCorey/GSRecomp/tree/offer/savestate-while-unpacking) | 9 | Yes: damage in The Lost Age, false guard reports in both |
| Windows: a save is no longer held open by the compiler | [offer/windows-save-held-by-compiler](https://github.com/RobertCorey/GSRecomp/tree/offer/windows-save-held-by-compiler) | about 105 | Not tried, see below |
| The Broken Seal: the Debug room freeze from your known issues | [offer/tbs-debug-room-freeze](https://github.com/RobertCorey/GSRecomp/tree/offer/tbs-debug-room-freeze) | 8 | Yes |
| The Broken Seal: Kolima's pond drains correctly in Extra Wide | [offer/kolima-pond-wide](https://github.com/RobertCorey/GSRecomp/tree/offer/kolima-pond-wide) | 33 | Yes |

**Old savestates and newer saves.** With saves in files 1, 2, 4 and the Autosave, load a savestate from before them, save in file 3 and quit. Only file 3 is left on the disk. Quitting without saving loses file 4 and the Autosave. Your README says that loading also puts back the in-game save, so part of this may be intended. With the fix, only the file you save to changes. Two things to know:

- If the disk has no saves at all, files that exist only in the savestate are no longer all written with the next save. Only the saved one is.
- The question before loading still says that the in-game save goes back too, so its text needs a change.

**Savestate during unpacking.** The guard kept watching the unpack from before the load. In 4 of 121 tries in The Lost Age, up to 60 KB of the loaded game's memory was overwritten. In our own version it also stopped the game once. We didn't see that on 0.9.7.

**Windows save.** The compiler that runs during play inherits the open `.tmp` file, so the save can't be renamed into place until it ends. If you quit first, the save is lost. We saw this with our version on Windows, and 0.9.7 has the same code. We haven't reproduced it on 0.9.7. This branch was adapted to 0.9.7 and only compile-checked, so please run it on Windows before using it.

**Debug room.** The new row in `rom_addresses.inc` was added by hand, because its generator isn't in the repository.

**Kolima's pond.** This may be the pond entry in your known issues. We left that line in the README.

## Other fixes

These are commits on our `beta-097` branch. Some need small changes to fit 0.9.7, as noted.

**Savestates made or loaded at an awkward moment.** About 240 lines. All seen on 0.9.7.
- Loaded with the Save menu open, A stops working in the field: [208ed53](https://github.com/RobertCorey/GSRecomp/commit/208ed53), [6805c3e](https://github.com/RobertCorey/GSRecomp/commit/6805c3e)
- Made during the New Game questions, the new game never begins: [7a772f5](https://github.com/RobertCorey/GSRecomp/commit/7a772f5)
- Made in Custom Battle's list of opponents: [c0855ec](https://github.com/RobertCorey/GSRecomp/commit/c0855ec)
- The Lost Age, loaded with the list of Golden Sun saves open: [7ebb5c6](https://github.com/RobertCorey/GSRecomp/commit/7ebb5c6)
- A damaged savestate is refused instead of loaded: [16dfe1c](https://github.com/RobertCorey/GSRecomp/commit/16dfe1c)
- Fits as it is: the last three. The others need adapting.

**Savestates in wide views.** Seen on 0.9.7. Both fit as they are.
- The Lost Age's room is shifted after loading, 17 lines: [c9f280e](https://github.com/RobertCorey/GSRecomp/commit/c9f280e)
- The room behind an open menu is lost, 335 lines: [0d06369](https://github.com/RobertCorey/GSRecomp/commit/0d06369)

**Starting and closing.** About 90 lines. All fit as they are.
- A damaged file in the cache of compiled code no longer stops The Lost Age from starting (seen on 0.9.7): [21e10d1](https://github.com/RobertCorey/GSRecomp/commit/21e10d1)
- No crash after "file is missing" (seen on 0.9.7): [0b44edf](https://github.com/RobertCorey/GSRecomp/commit/0b44edf)
- Windows: a crash on closing with the December 2026 mingw-w64 (not tried on 0.9.7): [4caa7e1](https://github.com/RobertCorey/GSRecomp/commit/4caa7e1)

**Safer file writing.** About 1,000 lines, the largest fix. Saves and settings are written beside the game, failed ones are tried again, and a full disk or a missing drive doesn't cost a save. It builds on the savestate fix at the top and needs merging by hand. Not tried on 0.9.7.
- Start with [552211e](https://github.com/RobertCorey/GSRecomp/commit/552211e), [138c768](https://github.com/RobertCorey/GSRecomp/commit/138c768), [2c4be34](https://github.com/RobertCorey/GSRecomp/commit/2c4be34), [32c434d](https://github.com/RobertCorey/GSRecomp/commit/32c434d), then [f8ac576](https://github.com/RobertCorey/GSRecomp/commit/f8ac576), [c0eed5c](https://github.com/RobertCorey/GSRecomp/commit/c0eed5c), [01de9cd](https://github.com/RobertCorey/GSRecomp/commit/01de9cd), [aef127a](https://github.com/RobertCorey/GSRecomp/commit/aef127a), [ea60515](https://github.com/RobertCorey/GSRecomp/commit/ea60515), [6db8324](https://github.com/RobertCorey/GSRecomp/commit/6db8324), [a16dfe1](https://github.com/RobertCorey/GSRecomp/commit/a16dfe1), [055d841](https://github.com/RobertCorey/GSRecomp/commit/055d841), [c88bbc2](https://github.com/RobertCorey/GSRecomp/commit/c88bbc2)
- On its own: a cut-off emulator save is refused at import, [a101bb3](https://github.com/RobertCorey/GSRecomp/commit/a101bb3)

**Game modes.** About 440 lines. Some of the Custom Battle commits need adapting. What isn't marked as seen wasn't tried on 0.9.7.
- The Lost Age: the new Djinn number repair also ran during saves and fights (seen on 0.9.7): [43e385d](https://github.com/RobertCorey/GSRecomp/commit/43e385d)
- Randomizer: broken Mimic chests, spells given twice or lost, nobody with Douse, Djinn fights of the wrong strength: [040782e](https://github.com/RobertCorey/GSRecomp/commit/040782e), [c46c109](https://github.com/RobertCorey/GSRecomp/commit/c46c109), [ce14894](https://github.com/RobertCorey/GSRecomp/commit/ce14894), [b553cfc](https://github.com/RobertCorey/GSRecomp/commit/b553cfc), [9a34532](https://github.com/RobertCorey/GSRecomp/commit/9a34532)
- Custom Battle: false "link was disconnected" (seen on 0.9.7), several giant bosses, crowded fights: [0af7457](https://github.com/RobertCorey/GSRecomp/commit/0af7457), [87fc048](https://github.com/RobertCorey/GSRecomp/commit/87fc048), [c10137e](https://github.com/RobertCorey/GSRecomp/commit/c10137e), [48a4e06](https://github.com/RobertCorey/GSRecomp/commit/48a4e06), [e23111b](https://github.com/RobertCorey/GSRecomp/commit/e23111b)
- Challenge Mode: after a lost fight without Felix, and Colosso's finals: [c8f1e9d](https://github.com/RobertCorey/GSRecomp/commit/c8f1e9d), [1c4d127](https://github.com/RobertCorey/GSRecomp/commit/1c4d127)
- New Game: going back from the choice of heroes (seen on 0.9.7), and Jenna's name screen (seen on 0.9.7): [6ea7119](https://github.com/RobertCorey/GSRecomp/commit/6ea7119), [743d1d0](https://github.com/RobertCorey/GSRecomp/commit/743d1d0)

**Wide views.** About 1,240 lines for backdrops, curtains, Reveal, battle effects and summons. Most were seen on 0.9.7. They build on each other, so they are best taken in order.
- Rooms and world map: [0f7e23c](https://github.com/RobertCorey/GSRecomp/commit/0f7e23c), [7939ec7](https://github.com/RobertCorey/GSRecomp/commit/7939ec7), [53bbfaa](https://github.com/RobertCorey/GSRecomp/commit/53bbfaa), [0e18ca7](https://github.com/RobertCorey/GSRecomp/commit/0e18ca7), [8dff953](https://github.com/RobertCorey/GSRecomp/commit/8dff953)
- Battles and summons: [e5ad054](https://github.com/RobertCorey/GSRecomp/commit/e5ad054), [d3b3fa9](https://github.com/RobertCorey/GSRecomp/commit/d3b3fa9), [b7c9f3b](https://github.com/RobertCorey/GSRecomp/commit/b7c9f3b), [66bf4bb](https://github.com/RobertCorey/GSRecomp/commit/66bf4bb), [e02294b](https://github.com/RobertCorey/GSRecomp/commit/e02294b), [5f129cf](https://github.com/RobertCorey/GSRecomp/commit/5f129cf), [d133331](https://github.com/RobertCorey/GSRecomp/commit/d133331), [7c7f2f5](https://github.com/RobertCorey/GSRecomp/commit/7c7f2f5), [b91700c](https://github.com/RobertCorey/GSRecomp/commit/b91700c), [2a56c69](https://github.com/RobertCorey/GSRecomp/commit/2a56c69), [66d9a99](https://github.com/RobertCorey/GSRecomp/commit/66d9a99), [a4d8f69](https://github.com/RobertCorey/GSRecomp/commit/a4d8f69)

**Closer to the console.** About 520 lines in the engine: sprite order, sound, timing and reads of empty addresses. All fit as they are. The sprite order was seen on 0.9.7, the rest wasn't tried.
- Sprites: [530114e](https://github.com/RobertCorey/GSRecomp/commit/530114e), [916ee94](https://github.com/RobertCorey/GSRecomp/commit/916ee94)
- Sound: [38ad31e](https://github.com/RobertCorey/GSRecomp/commit/38ad31e), [3eb96a2](https://github.com/RobertCorey/GSRecomp/commit/3eb96a2)
- Timing: [3ae261f](https://github.com/RobertCorey/GSRecomp/commit/3ae261f), [56e8ec5](https://github.com/RobertCorey/GSRecomp/commit/56e8ec5), [ac3e1aa](https://github.com/RobertCorey/GSRecomp/commit/ac3e1aa), [cd772f7](https://github.com/RobertCorey/GSRecomp/commit/cd772f7)
- Empty addresses: [a4f90fb](https://github.com/RobertCorey/GSRecomp/commit/a4f90fb), [f5ccff5](https://github.com/RobertCorey/GSRecomp/commit/f5ccff5), [9d95b03](https://github.com/RobertCorey/GSRecomp/commit/9d95b03), [d06130a](https://github.com/RobertCorey/GSRecomp/commit/d06130a)

**Two small Windows build fixes**, one or two lines each: the launcher with today's MSYS2, [windows-launcher-winnt](https://github.com/RobertCorey/GSRecomp/tree/windows-launcher-winnt), and the repository check with MSYS2's Git, [windows-audit-msys-git](https://github.com/RobertCorey/GSRecomp/tree/windows-audit-msys-git). Both are also open as pull requests 71 and 72.

## Larger additions

**Mac version.** About 1,100 lines, for Apple Silicon and macOS 13.3 or newer. Both games, the launcher and an app package. The launcher and package parts need merging by hand: [1007820](https://github.com/RobertCorey/GSRecomp/commit/1007820), [46c91a1](https://github.com/RobertCorey/GSRecomp/commit/46c91a1), [8ec07d5](https://github.com/RobertCorey/GSRecomp/commit/8ec07d5), [424c654](https://github.com/RobertCorey/GSRecomp/commit/424c654)

**Tests.** About 20,000 lines in [scripts/test](https://github.com/RobertCorey/GSRecomp/tree/beta-097/scripts/test), apart from the game code. One command builds both games from your own ROMs, plays them and checks each bug above that has a test. It can also play beside the original ROM on an emulator and compare the memory. It needs a small addition to the debug connection, [22544fe](https://github.com/RobertCorey/GSRecomp/commit/22544fe), which fits as it is.

**Release builds without a ROM.** About 1,100 lines. GitHub builds the Windows, Linux and Android downloads, and a script checks that nothing from the games is in them: [ba92f99](https://github.com/RobertCorey/GSRecomp/commit/ba92f99), [47ba9d1](https://github.com/RobertCorey/GSRecomp/commit/47ba9d1), [f127e27](https://github.com/RobertCorey/GSRecomp/commit/f127e27)

**Android.** About 370 lines. The app icon returns to the running game, and the file chooser is the phone's own. Tested on emulators only: [3465366](https://github.com/RobertCorey/GSRecomp/commit/3465366), [ff02e05](https://github.com/RobertCorey/GSRecomp/commit/ff02e05), [5587a6d](https://github.com/RobertCorey/GSRecomp/commit/5587a6d), [abdffbf](https://github.com/RobertCorey/GSRecomp/commit/abdffbf), [c954f2e](https://github.com/RobertCorey/GSRecomp/commit/c954f2e), [29806a8](https://github.com/RobertCorey/GSRecomp/commit/29806a8)
