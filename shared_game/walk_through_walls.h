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

// Where a game keeps what is asked below.
struct Field {
    std::uint32_t work;          // pointer to the field's own data (0: none)
    std::uint32_t keys;          // the keys held
    std::uint32_t blocked;       // in it: frames he has pushed, s16
    std::uint32_t cell;          // in it: pointer to the cell he stands on
    // Whether something waits for a push besides the triggers that say so:
    // by the third and fourth byte of the cell, or before him.
    bool (*waits)(gba::GbaBus* bus, std::uint32_t work, std::uint8_t kind, std::uint8_t more);
};

struct Pushing {
    std::uint32_t cell = 0, triggers = 0, keys = 0;
    int last = 0;
    bool answered = false, gave_up = false;
    unsigned long long frame = 0;
};
inline Pushing g_pushing;

// A loaded savestate begins afresh.
inline void reset() { g_pushing = {}; }

// Whether an actor is up to `reach` pixels from him, on the side of the keys held.
inline bool ahead(gba::GbaBus* bus, const Field& f, std::uint32_t hero, std::uint32_t actor, int reach) {
    const auto at = [bus](std::uint32_t a) { return static_cast<std::int32_t>(bus->read32(a)) >> 16; };
    const int x = at(actor + 8u) - at(hero + 8u), up = at(actor + 12u) - at(hero + 12u), z = at(actor + 16u) - at(hero + 16u);
    if (x < -reach || x > reach || z < -reach || z > reach || up < -16 || up > 16) return false;
    const std::uint32_t keys = bus->read16(f.keys);
    return (keys & 0x10u && x > 0) || (keys & 0x20u && x < 0) || (keys & 0x40u && z < 0) || (keys & 0x80u && z > 0);
}

// Doors, ladders, ledges and some events wait until he has pushed against
// something for up to 13 frames, which he never does on the debug path. So
// where one waits, the first push in a direction goes the game's own way. Once
// the game has answered it, that way is clear too; after 20 frames without an
// answer it is clear until the keys are let go.
inline bool pushes(const Field& f) {
    auto* bus = gbarecomp::active_bus();
    const std::uint32_t work = bus ? bus->read32(f.work) : 0;
    const std::uint32_t cell = work ? bus->read32(work + f.cell) : 0;
    if (!cell) return false;
    Pushing& p = g_pushing;
    const std::uint32_t triggers = bus->read32(work + 0x10u), keys = bus->read16(f.keys) & 0xF0u;
    const auto frame = runtime_current_frame();
    if (cell != p.cell || triggers != p.triggers || keys != p.keys) {
        p = {};
        p.cell = cell, p.triggers = triggers, p.keys = keys;
    } else if (frame > p.frame + 4) {
        p.gave_up = false;
    }
    p.frame = frame;
    if (p.answered || p.gave_up) return false;

    const std::uint8_t kind = bus->read8(cell + 2u);
    int limit = f.waits(bus, work, kind, bus->read8(cell + 3u)) ? 12 : 0;
    for (std::uint32_t row = triggers, n = 0; triggers && kind && n < 256; ++n, row += 12) {
        const std::uint32_t flags = bus->read32(row);
        if (flags == 0xFFFFFFFFu) break;
        // Kind 1, an exit, or 2, a step; 0x200, only when pushing; 0x800, after 3 frames.
        if ((flags & 0x200u) && ((flags & 0xFu) == 1u || (flags & 0xFu) == 2u) && bus->read8(row + 4u) == kind)
            limit = flags & 0x800u ? 2 : 12;
    }
    if (!limit) {
        p.last = 0;
        return false;
    }
    const int blocked = static_cast<std::int16_t>(bus->read16(work + f.blocked));
    p.gave_up = blocked > 20;
    // It answers on the frame after the last one seen here, and counts anew.
    p.answered = p.last >= limit && blocked < p.last;
    p.last = blocked;
    return !p.answered && !p.gave_up;
}

// The first of the two branches, the debug byte's.
inline int decide_first_branch(const Field& f, std::uint32_t original, std::uint32_t* out_decision) {
    if (gbarecomp::cheat_option_get(gbarecomp::kOptionWalkThroughWalls, 0) == 0 || pushes(f)) return 0;
    return decide_branch(original, out_decision);
}

}  // namespace gsr::walk_through_walls
