# What counts as right

`run.py board` reads this file. Each feature below has a rule in words and a line that names the checks that show it, so the rules and
the scoreboard cannot drift apart.

## The three answers

1. **With the extras off, the original game is the answer.** `run.py original` plays the original ROM on an emulator beside the
   recompiled game and compares what the game keeps in memory after every frame. Left out is only what the recompiled game does otherwise
   on purpose and always: nine save files, its own Hard Mode, the walking party leader; and what goes by chance in the original itself,
   such as a Psynergy bubble of The Lost Age that an interrupt hides for a frame, or which of two known words the console gives when a
   game reads where its BIOS is. `original/lockstep.py` lists them; adding to that list is a change of the rules.
2. **An extra has a written rule**, below. The rule says what the extra may change. Everything else stays as in the original.
3. **What is a matter of taste is decided by a person looking at it, once.** After that a change is noticed: `run.py prove` reports a
   check whose picture is no longer the same, with both pictures. Nobody can call a picture right by a test alone. The pictures are the
   game's, so they stay on your computer; only their hashes may be shared.

## Rules for everything

- The same presses give the same game, to the last byte and to the last tick of its clock: from run to run and on every system. A
  check that passes once and fails once has failed.
- An extra that is off changes nothing.
- No crash, no freeze, no lost or damaged save, whatever is on.

## Stable and beta

**Stable** features are what a release promises. Every box counts, and one that no test has filled counts as much as a failure.
**Beta** features work as far as we know and are marked so. Their boxes are scored apart, and only those that were tested. A beta feature
still may never damage a save or change a game that does not use it.

## A check that cannot run on a system

A label waits for every check that could be run on a system and was not, and for every check that failed. It does not wait for one that
**cannot** run there, when the check has passed on at least one system, on every system where it can run, and the list below names the
gap. "It takes long" or "I have no recording" is no such reason. The scoreboard makes no difference: these boxes stay untested, so that
everybody sees what nobody has tried.

| Check | Runs on | Why not elsewhere | Features with this gap |
|---|---|---|---|
| `window: *` | Mac | they press keys and read windows through macOS | Saves (`slow disk`), Window and controls, Starting and quitting, Cheats and save editor, Music mods |
| `engine: choose_rom` | Mac | it answers the Mac's own file window | Starting and quitting |
| `engine: the launcher builds` | Mac, Linux, Windows | Android has an app instead, which `android app` tests | Starting and quitting |
| `game: folder as rom *` | Mac, Linux, Android | in Windows the game looks for another ROM by itself, so nothing is refused; `damaged rom` leaves out the empty file there for the same reason | Starting and quitting |
| `engine: previous_version_import` | Mac, Linux, Windows | Android has no folder of an older release, and does not offer it | Import from an older version |
| `game: option tracker windows` | Mac, Linux | in Windows the tests play without a display, and SDL then has no OpenGL; on a PC with a display nobody has tried. On Android they are a page of the phone, not windows | Trackers and HP bars |
| `fuzz: random play, memory checked` | Mac, Linux | the build that checks memory is not made for Android, and the compiler used for Windows cannot make it | No crash or freeze |

One exception is not about what can run: **`full` counts from one system**. It is hours of recorded play that checks the story, not the
system, and `same: game` compares the systems. Main story, Saves, Savestates, Trackers and HP bars rest on it.

Missing, and not excused by the list, though the feature is stable: `tla full: playon` (nobody has recorded The Lost Age).
`tbs game: seamless ending` needs a recorded ending (`GSR_TEST_ENDING`). It is skipped without one, and a skip is no pass.

## Changing a rule or a check

The score may not rise by asking for less. `run.py board --keep` writes down the boxes that pass, the checks that show them and the test
files, and refuses when a box got worse, a check is no longer asked for, a label changed, or a test file changed without somebody saying
`--agreed FILE`. When a rule is wrong, change it here and say why in the commit.

## Features

A feature's `Shown by` names checks as `set: name`, where the name may hold `*`; `x20` asks for at least 20 of them, `tbs` or `tla` in
front for one game only. All of them have to pass. `nothing yet` keeps the box untested. The sets are what `run.py` calls `engine`,
`game`, `full`, `original`, `window` and `fuzz`; `same: game` asks that the memory in `game` is the same as on the other systems.

### Main story
- Label: stable
- Rule: It plays as the original does: walking, talk, menus, shops, fights, events, from New Game to the end. HP, items, coins, flags,
  positions and random numbers are the same after every frame. One thing is put right that the original never gets wrong by itself:
  a hero of The Lost Age whose numbers of set Djinn disagree with the Djinn that are set. Numbers that agree are never touched,
  and it happens only while the player walks about: not in a fight, a menu, a save or between two rooms.
  One fault of the original is put right on purpose: in Mars Lighthouse the Mars Star was lost, and with it the rest of the story, when
  Felix had 15 things and the empty Mythril Bag, which is taken back first, was not one of them. The star goes to the first hero in the
  party with room then, and only then; Felix still gets it whenever the original gives it to him.
- Shown by: `tbs game: travel`, `tbs game: opening`, `tla game: places`, `game: fight`, `original: rooms * x190`, `original: people * x190`,
  `original: events * x190`, `original: menus * x190`, `original: battles * x370`, `tla original: ship * x64`,
  `tla original: recorded * x45`, `tbs full: playon: * x600`, `tbs full: bosses: * x70`, `tbs full: summons: * x48`,
  `tbs full: levels: * x12`, `tla full: playon: *`, `tla game: djinn counts *`, `tla game: mars star *`

### Same on every system
- Label: stable
- Rule: The same presses lead to the same memory and the same clock on Mac, Linux, Windows and Android.
- Shown by: `same: game`

### Processor and console
- Label: stable
- Rule: The translated code does what the console's processor, timers, sound and picture chips do.
- Shown by: `engine: *_tests x15`, `engine: test_rom_arm`, `engine: test_rom_thumb`, `engine: the engine builds`

### Saves
- Label: stable
- Rule: What was saved comes back: place, party, items, coins, flags. The original can load it, and this can load the original's. A power
  cut while saving leaves the old save or the new one, never neither. A saves folder that is missing is made; while nothing can be
  written, or the disk is full, the old save stays, the game says so, and it writes the new one as soon as it can.
  A slow disk holds up neither picture nor sound, and quitting waits for it.
- Shown by: `game: save`, `game: save twice *`, `game: save disk *`, `game: late files alone *`, `engine: file_replace`, `engine: file_writer`, `window: slow disk`, `original: saves * x190`, `tbs full: saves: * x600`,
  `tbs full: ownsave: * x15`

### Savestates
- Label: stable
- Rule: Loading one puts everything back as it was, also in a newly started game, with a menu or a question open, and after the view size
  changed. A damaged one is refused and the game goes on. The save files on the disk stay as they are until the player saves in the
  game, and then only the file that is saved changes, as with the Autosave; only when they hold no file at all, the savestate's files
  go there with that save; a save that was under way never leaves half a file.
- Shown by: `game: savestate`, `game: savestate * x4`, `game: savestate keeps files *`, `game: savestate brings files *`, `engine: save_merge`, `game: damaged savestate *`,
  `game: speed sign after load *`, `tbs full: states: * x24`

### Sound
- Label: stable
- Rule: It sounds as the original does: the same notes and samples, no gaps, no clipping. Only an ear can say whether that is pleasant.
- Shown by: `game: sound`, `original: sound * x570`

### Wide views
- Label: stable
- Rule: You see what a Game Boy with a larger screen would show. The console's picture is in there, unchanged; near a room's edge the view
  stops earlier, so it is not always in the middle. Scenery, people, weather and effects go on to the edges. Black is right only
  where the room itself ends. Nothing is shown twice, cut off, or left standing. Text boxes, menus and the money window may
  stand elsewhere. The size of the view changes no play: the same presses lead to the same spot, and fights go the same way, blow
  by blow. Where the original has nothing to go by, such as what lies past the end of a painted sky, the picture goes on in its own
  pattern, and a person decides.
- Shown by: `game: same play *x* x2`, `game: same picture *x* x2`, `game: fight *x* x2`, `tbs game: travel *x* x2`,
  `tla game: places *x* x2`, `game: arena after hit * x2`, `game: backdrop ends *`, `game: door curtain * x2`, `game: map opens * x2`,
  `game: party legs * x2`, `game: reveal circle * x2`, `tbs game: monster breath * x2`, `tbs game: neptune sea * x2`,
  `tbs game: stars beside * x2`, `tbs game: torn away * x2`, `tbs game: lamp light *`, `tbs game: pond drain *`, `tbs game: quake line *`,
  `tbs game: ship under water *`, `tbs game: xian dust * x2`, `tla game: charon land * x2`, `tla game: daedalus forest * x2`, `tla game: loose light rays *`,
  `tla game: monster fire * x2`, `tla game: summon wing * x2`, `tla game: twin shear * x2`, `tla game: ulysses circle * x2`

### Window and controls
- Label: stable
- Rule: Every key, button and stick reaches the game once, for as long as it is held, and does nothing else. Keys chosen in the F1 menu are
  still the same after a restart. Full screen, window sizes, view sizes, the F1 menu and pauses leave the game as it was. It runs at the
  console's speed. Every setting of the F1 menu can be changed, is the same after a restart, and changes only what it says.
- Shown by: `game: every button *`, `window: keyboard`, `window: controller`, `window: two controllers`, `window: changed keys`, `window: changed buttons`,
  `window: odd keys`, `window: full screen`, `window: sizes`, `window: next start`, `window: views`, `window: menu`, `window: settings`, `window: pauses`, `window: steady`

### Starting and quitting
- Label: stable
- Rule: It starts from the launcher or says in words why not. It ends when told to, at any moment, without a crash. The launcher's settings
  are there again the next time; when they cannot be written, the old ones stay. A ROM that is damaged or of the other game is refused in words and
  changes nothing that was there.
- Shown by: `engine: settings_file`, `engine: update_check_* x2`, `engine: choose_rom`, `game: damaged rom *`, `game: start refused *`, `game: folder as rom *`, `game: closing *`, `engine: the launcher builds`, `window: early load`,
  `window: quitting`, `window: launcher`

### No crash or freeze
- Label: stable
- Rule: Whatever is pressed, saved, loaded or resized, the game goes on, and touches no memory that is not its own.
- Shown by: `fuzz: random play, memory checked`

### Seamless mode
- Label: stable
- Rule: After the ending The Lost Age begins with the team, Djinn, items, coins and choices of the finished game, as the original's own
  transfer gives them. The finished game's file stays as it is.
- Shown by: `tla original: transfer * x4`, `tbs game: seamless ending`, `tbs game: seamless`, `tbs game: seamless refused *`, `tla game: seamless`, `tla game: import list *`, `tla game: skipped name question *`, `game: beta modes and seamless`

### Importing saves
- Label: stable
- Rule: A save from an emulator comes in whole or is refused; what was there is kept. Progress that an older version kept beside the ROM,
  or that lies beside a chosen ROM, comes along; of two different files with one name both are kept.
- Shown by: `nothing yet`, `engine: emulator_save`, `engine: collection_storage`

### Autosave
- Label: stable
- Rule: It never touches the player's own files, and what it saved can be continued.
- Shown by: `game: option autosave`, `tla game: autosave row *`

### Battle speed
- Label: stable
- Rule: With the same choices a fight at 2x or 4x goes the same way, blow by blow, only faster.
- Shown by: `game: option battle speed`

### Walking speed and encounters
- Label: stable
- Rule: Walking faster leads to the same places and through no wall. Fewer fights are the same fights.
- Shown by: `game: option walking speed`, `game: option encounter rate`, `game: option encounters`, `game: option same fights`

### Better Psynergy
- Label: stable
- Rule: A shortcut does what choosing the Psynergy in the menu does, at the same cost.
- Shown by: `game: option better psynergy`, `game: option auto psynergy`, `game: option select only`, `game: option psynergy ring`, `game: option retreat travel`,
  `game: reveal circle * x2`

### Trackers and HP bars
- Label: stable
- Rule: They only show: what they say agrees with the game's memory, and nothing in it changes.
- Shown by: `game: option tracker lists`, `game: option tracker windows`, `engine: tracker_place`, `game: beta randomizer treasure * x4`, `game: beta randomizer gifts`,
  `game: beta randomizer djinn * x3`, `tbs full: saves: * x600`, `game: option enemy hp bar`

### Cheats and save editor
- Label: stable
- Rule: They change what they name and nothing else, and off is off. A fight that Infinite HP keeps from ending says so.
- Shown by: `game: option rewards`, `game: option infinite`, `tbs game: option opening fight`, `game: option drop chance`, `game: option debug rooms`, `window: save editor`, `game: option save editor`

### Walk through walls
- Label: stable
- Rule: With the cheat on, the hero passes walls, cliffs and people; doors, exits and events work as before. Off, and in Challenge Mode,
  he is stopped where the original stops him.
- Shown by: `game: option walk through walls`, `game: option through people not doors`

### Custom Battle
- Label: stable
- Rule: The chosen enemies and arena come, the fight ends, and the party and the save are afterwards as they were.
- Shown by: `game: beta custom battle`, `game: beta custom battle crowded`, `game: beta custom battle giant`, `tla game: beta custom battle alone`, `tla game: beta custom battle story boss`, `game: custom battle link *`

### Hard Mode
- Label: stable
- Rule: Enemies have the higher numbers that the menu names, once and not twice, also after loading. Nothing else changes.
- Shown by: `game: beta hard`, `game: beta hard switched`

### Randomizer
- Label: stable
- Rule: The same seed and choices give the same run, on every system. The run survives saving. Nothing the story needs disappears.
  Every seed can be finished: what the story asks for stays where it is, and somebody knows each Psynergy that puzzles need.
  Every treasure, shop and gift holds what the run says, and every place of a Djinni gives one Djinni, all different,
  as strong in a fight as the place's own; a Mimic
  stays a Mimic, and what the draw put on one of the eight in The Lost Age is found nowhere (nothing the story needs).
  Loading a file without a run brings the usual game back.
- Shown by: `game: beta randomizer`, `game: beta randomizer *`, `game: option seed sheet`, `engine: mode_rules`, `engine: random_treasure_equipment`

### Challenge Mode
- Label: stable
- Rule: Only the chosen heroes fight. The choice survives saving.
- Shown by: `game: beta challenge`, `game: beta challenge defeat`, `game: beta challenge revive`, `tbs game: beta challenge finals`, `tbs game: beta challenge lesson loaded`, `tla game: beta challenge lesson`, `tla game: beta challenge full bag`, `game: challenge pick again *`

### Music mods
- Label: stable
- Rule: A recording plays where its song would and loops where it loops; without one the original's music plays. A song picked for a
  place or a fight is heard there; with no picks, or while they are not switched on, nothing changes.
- Shown by: `window: music mod`, `game: option music choice`

### Second screen
- Label: beta
- Rule: Android only, with a second display: it shows what the game's memory says. A tap does what the game's own menu would do, at the
  same cost, or nothing. Without a second display, or switched off, nothing changes.
- Shown by: `nothing yet`, `game: option second screen`, `game: option second screen menu`

### Import from an older version
- Label: stable
- Rule: The player's files come over from the folder of an older release. What is here already is never replaced, a save stays together
  with its savestates, and the old folder stays as it was. Not offered on a Mac or on Android, where the files are kept outside the program.
- Shown by: `engine: previous_version_import`

### Other languages and romhacks
- Label: beta
- Rule: The main story's rule, with that ROM as the original. This includes the Arabic patches of the Japanese ROMs.
- Shown by: `nothing yet`, `engine: arabic_text`
