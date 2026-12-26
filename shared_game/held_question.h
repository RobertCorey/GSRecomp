// The New Game questions in a savestate, both games.
//
// While a question is open the game waits in its frame routine, and only the
// runner knows where it goes on afterwards. A state without this stood still on
// the title picture for good. It follows the room behind a menu in the state's
// host section (room_behind_menu.h); a build that does not know it skips it.
#pragma once

#include <array>
#include <cstdint>

#include "snapshot.h"

namespace gsr {

struct HeldQuestion {
    enum Wait : std::uint8_t { kNone, kOpen, kAnswered, kResuming };
    std::uint8_t wait = kNone;
    std::uint32_t pc = 0;               // the held entry, its arguments and return address
    std::array<std::uint32_t, 4> args{};
    std::uint32_t back = 0;
    std::uint8_t names = 0;             // "Name the other characters?": the runner's own enum
    std::uint8_t pending = 0;           // the runner's own bits: chosen, to be done when the game begins
    std::array<std::uint8_t, 16> run{}; // The Lost Age: the randomized run an import brought

    static constexpr std::uint32_t kMark = 0x31515148u;  // "HQQ1"; another layout takes another

    void write(gbarecomp::debug::SnapshotWriter& w) const {
        w.u32(kMark);
        w.u8(wait);
        w.u32(pc);
        for (std::uint32_t a : args) w.u32(a);
        w.u32(back);
        w.u8(names);
        w.u8(pending);
        w.bytes(run.data(), run.size());
    }
    // Nothing is held in a state that has none, or a damaged one.
    static HeldQuestion read(gbarecomp::debug::SnapshotReader& r) {
        HeldQuestion q;
        if (!r.ok() || r.remaining() < 4 || r.u32() != kMark) return {};
        q.wait = r.u8();
        q.pc = r.u32();
        for (std::uint32_t& a : q.args) a = r.u32();
        q.back = r.u32();
        q.names = r.u8();
        q.pending = r.u8();
        r.bytes(q.run.data(), q.run.size());
        return r.ok() && q.wait <= kResuming && q.names <= 2 ? q : HeldQuestion{};
    }
};

}  // namespace gsr
