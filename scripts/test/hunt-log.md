# Bug hunting, round by round

A round: `run.py hunt rooms tbs` and `tla` play every room in four set-ups that must agree and list where they do not. One lead is
looked at, played, and turned into a check in `bugs/` that fails. Then the fix, `run.py prove`, the rooms again, and
`run.py score --keep`, which refuses the round if a kept check is gone, changed or failing, or if any room got worse. What was
tried and did not work is written down here too, so that nobody tries it twice.

## Rounds

**1. A line of stray pixels under a shaking room** (The Broken Seal, map 13, wide views). The renderer cut the room off with the
camera as work RAM has it at VBlank. While the room shakes, that is already the next frame's. The room's edges now go with the
scroll the frame was shown with. `bugs/quake_line.py`: 20 of 60 frames had the line, now none.

**2. Most of the ship under water missing** (The Broken Seal, map 188, wide views). A layer was scrolled to -2, read as 65534, which
names no place in the room's map, so its margins stayed black. The layer's own record names the place and is now used.
`bugs/ship_under_water.py`: 10% of the picture was there, now 83%.

**Also in these rounds, in the tests themselves.** Options left by one run (battle speed) changed the next one, because the game
writes `game_options.ini` beside the program. Every run now has its own folder. `prove` had called fights CHANGED because of it.

## What the finder reports that is no bug

- Text boxes, the menu and the money window stand elsewhere in the wide views. That is meant.
- Rain, dust, sparks and fireflies fall at other places in a wider view.
- Animated water one step apart, and a walk that starts one frame later.
- Room 201 of The Broken Seal stops with a BIOS address in every set-up. It is not a real room.
