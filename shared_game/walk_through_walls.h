#pragma once

#include <cstdint>

#include "game_options.h"
#include "gba_bus.h"
#include "runtime_bus_bridge.h"

// Walk through walls (F1 > Cheats), one copy for both games. Each sends the
// player down its own leftover debug path, which skips the field walking
// routine's wall, cliff and people tests, except in front of a door (pushes).
// Off is the game's own path.
namespace gsr::walk_through_walls {

// The decision for either `beq` that guards a game's debug path (the debug
// byte's, then the L key's), as a conditional-branch override. While the
// cheat is on, the branch is not taken, so the debug path runs. While it is
// off, the game's own decision stands (its debug byte is clear).
inline int decide_branch(std::uint32_t original, std::uint32_t* out_decision) {
    if (gbarecomp::cheat_option_get(gbarecomp::kOptionWalkThroughWalls, 0) == 0) return 0;
    *out_decision = 0u;
    return original != 0u;
}

// Where a game keeps what is asked below, and which cells it answers to a push
// against them besides those with a push trigger.
struct Field {
    std::uint32_t work;          // pointer to the field's own data (0: none)
    std::uint32_t keys;          // the keys held
    std::uint32_t blocked;       // in it: frames he has pushed, s16
    std::uint32_t cell;          // in it: pointer to the cell he stands on
    bool (*push_cell)(std::uint8_t kind, std::uint8_t more);
};

// Doors, ladders, ledges and some events wait until he has pushed against
// something for up to 13 frames, which he never does on the debug path. So on
// a cell that has one, the first push in a direction goes the game's own way.
// Once the game has answered it, or 20 frames later, that way is clear too.
inline bool pushes(const Field& f) {
    static std::uint32_t s_cell = 0, s_triggers = 0, s_way = 0;
    static int s_limit = 0, s_last = 0;  // limit 0: nothing waits here
    auto* bus = gbarecomp::active_bus();
    const std::uint32_t work = bus ? bus->read32(f.work) : 0;
    if (!work) return false;
    const std::uint32_t cell = bus->read32(work + f.cell), triggers = bus->read32(work + 0x10u);
    const std::uint32_t way = bus->read16(f.keys) & 0xF0u;
    if (cell != s_cell || triggers != s_triggers || way != s_way) {
        s_cell = cell, s_triggers = triggers, s_way = way;
        s_limit = s_last = 0;
        if (!cell) return false;
        const std::uint8_t kind = bus->read8(cell + 2u);
        if (f.push_cell(kind, bus->read8(cell + 3u))) s_limit = 12;
        for (std::uint32_t row = triggers, n = 0; triggers && kind && n < 256; ++n, row += 12) {
            const std::uint32_t flags = bus->read32(row);
            if (flags == 0xFFFFFFFFu) break;
            // Kind 2, a step; 0x200, only when pushing; 0x800, after 3 frames.
            if ((flags & 0x20Fu) == 0x202u && bus->read8(row + 4u) == kind)
                s_limit = flags & 0x800u ? 2 : 12;
        }
    }
    if (!s_limit) return false;
    const int blocked = static_cast<std::int16_t>(bus->read16(work + f.blocked));
    if (blocked > 20 || (blocked < s_last && s_last > s_limit)) return s_limit = 0;
    s_last = blocked;
    return true;
}

// The first of the two branches, the debug byte's.
inline int decide_first_branch(const Field& f, std::uint32_t original, std::uint32_t* out_decision) {
    if (gbarecomp::cheat_option_get(gbarecomp::kOptionWalkThroughWalls, 0) == 0 || pushes(f)) return 0;
    return decide_branch(original, out_decision);
}

}  // namespace gsr::walk_through_walls
