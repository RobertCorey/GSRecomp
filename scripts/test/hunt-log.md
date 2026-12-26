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

**3. The battle speed sign outside battle** (The Broken Seal). Fight with a higher Battle Speed, then load a savestate from before the
fight: ">>" stayed on the screen in rooms and on the world map. The sign shows while the last battle frame is recent, and loading a
state moves the frame counter back. The Lost Age already asked for both ends. Found because the finder loads a savestate before every
room: nine rooms in a row had the same 66 pixels too many. `bugs/speed_sign_after_load.py`. Asking for both ends was not enough: the
number of the last battle frame comes round again after the load, and the sign was back for two frames (room 144). It is now
forgotten when the frame counter goes back.

**4. Backdrops that end before the picture does** (both games, wide views). Sky, sea and hills are drawn just large enough for the
console. Beside the ship's mast (The Broken Seal, 110) stood black and bare brown, on the top of a lighthouse (The Lost Age, 33)
a strip of another picture, above the sky of 176 a black bar. `shared_game/backdrop_ends.h` measures the picture in the room's map and
goes on with its own repeat. `bugs/backdrop_ends.py`. Tried on the way:
- Mirroring the picture above its first row: upside-down hills in room 36 and, beside a cliff, scraps of tiles that were never meant to
  be seen. Now only plain sky goes on upward.
- Taking metatile 0 as "nothing there": in some rooms it is part of the sky. It counts as empty only if its four tiles are the same.
- Looking for the ends in steps of 16 pixels: the mast's sky starts 8 pixels into a metatile.

**5. The curtains at every door** (both games, views higher than the console's). Two curtains close, one on the even lines and one on the
odd ones. Above and below the console's 160 lines one was solid black and the other missing, because those lines all copied line 0 or
159. They now go on in turn. `bugs/door_curtain.py`.

**6. Loose light rays beside a room** (The Lost Age, map 193, Extra Wide). Under each window falls a ray of light. The see-through layer
they are on was taken for light over the whole view, like Champa's sun, and its pattern was repeated, also in the black beside the
room. A layer that matches the room's own map to the last tile is now drawn from that map. `bugs/loose_light_rays.py`.
- The first version did that for every such layer. The rock around six small caves (70, 73, 75, 77, 136, 177) went black in the wide
  views, and the score did not notice, because the console's picture was still inside. Only layers with gaps count now, and `score`
  compares how much of each wide picture is not black.

**7. Isaac gone in the dark** (The Broken Seal, Altmiller Cave, maps 147 to 152, Extra Wide). The light around the leader is a window the
game cuts line by line, and only on the console's 160 lines. With Isaac outside them neither the light nor Isaac was drawn. The wide
view already knew the door's window of that kind (effect 9), but not the cave's (effect 77, taller and 8 pixels lower).
`bugs/lamp_light.py`.

**8. Kolima's pond while it drains** (The Broken Seal, map 43, Extra Wide). The game swaps the pond line by line on the console's first
53 lines, counting on the camera to stand at 320. Extra Wide holds it at 272, so other rows of the room, some never drawn, showed up
in the middle of the picture. The changing layers now come from the room's map, and the lines run up from the pond's last row.
`bugs/pond_drain.py`: 33 of 180 lines showed something else, now none.

**9. Tret Tree's see-through circle** (The Broken Seal, map 46, Extra Wide; upstream issue 54). No bug left: at 16 places all over the
tree the circle is whole and around the leader.

**10. Legs under the menu** (both games, battles in views higher than the console's). While the player picks a target the camera is
close, and the party stands behind the text's rows, which lie in front of everything but end with the console's picture. The legs
showed again below. Nobody is drawn there now. `bugs/party_legs.py`: 482 pixels, now none. The first two repairs did nothing: the
window's mask is not drawn at all while no window is on, and the band's numbers stay in WIN0V though the window is off.

**11. The fight torn away only in the middle** (The Broken Seal, views wider than the console's; seen with Boreas and Neptune).
These summons tear the fight away line by line and bring their own sky in the same way. The first half is black paint on the spell's
canvas, the second a window that opens on every line; the margins followed neither. `bugs/torn_away.py`: 34 of 34 lines, now none.

**12. Neptune's sea ends in the open** (same views). The game lays five waves of 32 pixels side by side, as many as its screen takes.
Such a row now goes on past the canvas. `bugs/neptune_sea.py`: 36 of 360 and 156 of 480 columns without sea, now none.

**13. The curtain and the stars only in the middle** (same views; Meteor, and Outer Space, the last boss's). Both lie on a canvas of 128
pixels that the console shows nearly twice side by side; the margins took it for one spell's picture and left it out.
`bugs/stars_beside.py`.

**14. A second magic circle at the left** (The Lost Age, Ulysses; both games, Meteor; views wider than the console's). The game's layer
starts over after 256 pixels, so what stood at the right came back at the left. The margins already left such copies out for spells
drawn on two of the three layers; now on the third as well. `bugs/ulysses_circle.py`: 1984 and 4406 pixels of a second circle, now none.

**15. A seam in the summons' own landscapes** (The Lost Age, Charon and Iris; same views). The landscape is 256 pixels wide and its ends
do not meet, and Charon's star is painted onto it. The margins now show it mirrored, as it was before anything was painted on it; a
landscape whose ends do meet is left alone. Charon's flash, as wide as his canvas, now goes on to the edges. `bugs/charon_land.py`.
The first repair kept a picture with a wrong strip at the bottom: the game brings the landscape in line by line, so it is kept row by row.

**16. Daedalus's forest and rockets** (The Lost Age, same views). The forest is a row of sprites as long as the console's screen; it now goes
on, since its last piece has the first one's picture. His rockets stop dead once they are off the console's screen, and go on smoking
there: both are left out. `bugs/daedalus_forest.py`: 72 and 192 columns without forest, 1056 pixels of smoke, now none. Azul, who drifts
to a stop at the right in the same way, is kept: he still moves, and so do the fighters whom a close camera leaves off the screen.

**17. The world map opens in a small box after a fight** (both games, views wider than the console's; after every fight there). The game
opens and closes the map by the display mode: 2 on the lines that show it, 0 on the black ones. Such a frame was taken for one of mode
0, which has no world map beside the console's picture. `bugs/map_opens.py`: 148 rows, now none.

**18. The arena goes black at the sides after a hit** (both games, views wider than the console's; in every fight). Once a hit's sparks are
gone, the layer they were on holds the arena again, but only on the arena's own lines; on the black lines above and below, and in the
registers at the end of the frame, it is still set to the spell's canvas. The margins believed the end of the frame. Now each line is
asked. `bugs/arena_after_hit.py`: 44 and 26 frames of 1100, now none.

**19. Reveal leaves the hero in the dark** (both games, views wider than the console's, near a room's edge, where the camera stops and the
hero stands beside the console's picture). Beside that picture everything was simply black while Reveal is on. The circle is now drawn
from the game's own centre, size and ripple, checked against the console's rows (`shared_game/reveal_window.h`). `bugs/reveal_circle.py`.

**20. Two monsters' breath** (The Broken Seal, wide views). Storm Blessing (Thunder Lizard) is one picture of a bolt that ends in a
straight cut beside the console's picture; it goes on with its mirror image now. Dark Blessing (Kraken) had black streaks beside its smoke since
round 12's fix for Neptune, which takes a black last pixel for a torn arena; not any more where captured artwork lies on the canvas.
`bugs/monster_breath.py`.

**21. Sparks laid on twice** (The Lost Age, all wide views, every attack whose sparks add up). The game's stamps begin with a stub that
runs on into the same routine, and the capture took both for a call: beside the console's picture everything was drawn a second time.
**22. A monster's beam breaks off** (The Lost Age: Beam, Cycle Beam, Searing Beam, Extra Wide). Four pieces of 32 pixels; it goes on now.
**23. A grey bar in Cruel Ruin's sky** (the last boss of The Lost Age, wide views). The sky is as wide as the console's screen and the two
blank tiles after it were mirrored with it. All three: `bugs/monster_fire.py`. Found by giving every monster's attacks to the foes of one fight
(enemy id at +0x128 in The Broken Seal, +0x14A in The Lost Age, with plenty of PP, or they only hit).

**24. Twin Shear cut off at both sides** (The Lost Age, wide views). The blades are pictures of half the console's screen each; beside it
their edge columns go on outwards, at the slope they have there. `bugs/twin_shear.py`.

**25. Stray letters in the save list** (The Lost Age; "No autosaved d)ata" in the empty Autosave row). The runner stops translated code at
any instruction and goes on from there later. In a function without an entry at that place, it went on in the interpreter and then in a
healed copy, and neither asks the game's hooks, so one of the game's own letters came through. The recompiler now lets every function with
a hooked instruction be resumed anywhere, in both games. `bugs/autosave_row.py`, and a case in `function_finder_tests`.

**26. Holes in the summons** (The Lost Age, wide views). The rule of 16 against smoke that stands still beside the console's picture took
everything that appeared there and rested for four frames: the wing of Eclipse's dragon and a piece of Azul's neck were cut off, and Flora's
petals flickered or hung in the air. Now a thing must have been seen running first; small ones that wait at the edge stay out until they
move. A reviewer doubted the rule; comparing all 29 summons with and without it showed what it hid. `bugs/summon_wing.py`.

**Open:** Poison Flow ends where its picture ends; in Tornado a trail stays a few frames longer beside the console's picture.

**Looked at without a find:** every Psynergy (349), the attacks of every monster of both games (164 and 378), cast in Extra Wide and measured for
cut edges; 28 casts of Psynergy outside fights beside the console's picture.

## What the finder reports that is no bug

- Text boxes, the menu and the money window stand elsewhere in the wide views. That is meant.
- Rain, dust, sparks and fireflies fall at other places in a wider view.
- Animated water one step apart, and a walk that starts one frame later.
- Pictures of the curtains look grey in some viewers. The colours are right; single lines of colour do not survive a JPEG.
- One frame of bright pixels in The Lost Age 98, 289, 291, 296 and The Broken Seal 16: glittering water and driven snow.
- What was left on the stacks (0x03007800 up to the stack pointer, and the interrupts' own) differs, also between two runs of the same
  set-up when the computer is busy. The finder leaves it out.
- The Lost Age 275 with a striped patch in the black: the door's curtain, just starting.
- The Lost Age 99, 106, 156, 163, 303: text in one view and none yet in another, because these rooms open a few frames later.
- Room 201 of The Broken Seal stops with a BIOS address in every set-up. It is not a real room.

## Leads not followed yet

- Neither game's battles, menus and cutscenes are in the sweep yet, nor rooms entered by their second door.
