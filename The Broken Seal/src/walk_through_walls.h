#pragma once

#include <cstdint>
#include "../../shared_game/walk_through_walls.h"
#include "rom_version.h"

// Walk through walls (F1 > Cheats, shared_game/walk_through_walls.h). The
// player's field walking routine 0x0800EBEC tests each step
// with 0x080120DC (2: wall tile, 1: ground over 8 px higher, -1: over 12 px
// lower) and then tests the other objects; any failure stops or slides the
// player. Before those tests the developers left a path that skips them all:
// when the debug byte [0x03001F54] is set and L is held ([0x03001AE8] &
// 0x200), `b 0x0800F0C6` moves the player straight to the point ahead with
// no wall or people tests. The cheat takes that path by deciding its two
// `beq`s as not taken; the debug byte itself is never written.
namespace gsr::walk_through_walls {

const std::uint32_t kDebugByteBranchPc = gs::rom(0x0800ED22u);  // beq: byte 0
const std::uint32_t kDebugKeyBranchPc = gs::rom(0x0800ED34u);   // beq: L up

// Kinds of cell: 252 a ledge, 253 a ladder, 254 a gap to jump.
inline const Field kField{gs::ram(0x03001EBCu), gs::ram(0x03001AE8u), 0x19Cu, 0x1B8u,
                          [](std::uint8_t kind, std::uint8_t) { return kind >= 252 && kind <= 254; }};

}  // namespace gsr::walk_through_walls
