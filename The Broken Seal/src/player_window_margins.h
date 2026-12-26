// The window that follows the leader, continued into the widened view's
// margins. The room wipes use it, and so does the top of Tret Tree, where the
// branches turn see-through around the player (GitHub #54).
//
// The renderer can fit such a window from the rows of the console's 240x160
// picture (fit_iris_window), but a tall view shows the leader well above that
// picture: too few rows of the window are left, or none. The game's own
// numbers always place it.
//
// Window effect 9 (ROM 0x0808FC32; the same code and RAM in every supported
// ROM, the German slots 0x10 higher):
//   - Effect block [field slot + 0x5C]: type s16 +0x528, size k u16 +0x52A.
//     k counts 0..31; with bit 5 set it counts down from 32.
//   - Centre: the leader, actor [[actor slot] + 0x14 + id * 4], id
//     [0x02000434]. x = actor+8 - camera x, y = actor+0x10 - actor+0xC -
//     camera y - 16 (16.16; the camera in whole pixels).
//   - Row y's half-width is sqrt((5k)^2 - 1.5 (y - cy)^2), cut to whole
//     pixels, and its edges clamp to 0..240.
// Measured on 11 captures of a running wipe: all 160 rows match. Memory is
// one frame ahead of the rows on screen (k one step of 2 further). So the
// nearest size and centre that give the rows' exact edges are used; when none
// does, there is no window here and the renderer's own fit decides.
//
// Tret's treetop (overlay rom_7a67d8, 0x0200815C and 0x02008200) starts
// effect 9 with size 10 and only blending off outside (WINOUT 0x001F).
//
// Altmiller Cave (maps 147 to 152) is dark: the light around the leader is
// window effect 77 at size 5. The leader and the light were gone once they
// stood outside the console's picture. It differs from effect 9 in its centre,
// 8 pixels above the feet, and its shape, sqrt((5k)^2 - 0.75 (y - cy)^2).
#pragma once

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstdlib>

#include "field_scene.h"
#include "../../shared_game/reveal_window.h"

inline bool golden_sun_player_window_margins(
        const gsr::FieldScene& scene, gsr::SceneMargins& margins,
        const std::uint8_t* ewram, std::size_t ewram_bytes,
        const std::uint8_t* iwram, std::size_t iwram_bytes,
        std::uint32_t field_slot, std::uint32_t actor_slot) {
    const auto word = [&](std::uint32_t address) -> std::uint32_t {
        const bool external = (address >> 24) == 0x02u;
        if (!external && (address >> 24) != 0x03u) return 0u;
        const std::uint8_t* memory = external ? ewram : iwram;
        const std::size_t size = external ? ewram_bytes : iwram_bytes;
        const std::size_t at = address & 0x00FFFFFFu;
        if (!memory || at + 4u > size) return 0u;
        return memory[at] | memory[at + 1] << 8 | memory[at + 2] << 16 |
               static_cast<std::uint32_t>(memory[at + 3]) << 24;
    };
    const std::uint32_t block = word(field_slot + 0x5Cu);
    const std::uint32_t type_and_size = word(block + 0x528u);
    const unsigned type = type_and_size & 0xFFFFu;
    if (type == 8u) {
        const std::uint32_t view = word(field_slot);
        if (view == 0u) return false;
        const auto pixels = [&](std::uint32_t at, std::uint32_t camera) {
            return static_cast<int>(static_cast<std::int32_t>(
                word(at) - (word(camera) & 0xFFFF0000u)) / 65536);
        };
        return gsr::reveal_window(scene, margins.iris,
                                  pixels(block + 0x52Cu, view + 0xE4u),
                                  pixels(block + 0x530u, view + 0xE8u) - 16,
                                  type_and_size >> 16);
    }
    if (type != 9u && type != 77u) return false;
    const int above_feet = type == 9u ? 16 : 8;
    const double flat = type == 9u ? 1.5 : 0.75;
    const std::uint32_t id = word(0x02000434u);
    if (id > 0xBFu) return false;
    const std::uint32_t field = word(field_slot);
    const std::uint32_t actor = word(word(actor_slot) + 0x14u + id * 4u);
    if (field == 0u || actor == 0u) return false;
    const auto whole = [](std::uint32_t v) {
        return static_cast<int>(static_cast<std::int32_t>(v) / 65536);
    };
    const int state_x = whole(word(actor + 8u) - (word(field + 0xE4u) & 0xFFFF0000u));
    const int state_y = whole(word(actor + 0x10u) - word(actor + 0xCu) -
                              (word(field + 0xE8u) & 0xFFFF0000u)) - above_feet;

    const auto rows_match = [&](int cx, int cy, int radius) {
        for (int y = 0; y < gsr::FieldScene::kRows; ++y) {
            const std::uint8_t* io = scene.registers_for_row(y);
            if (((io[1] >> 5) & 1u) == 0u) return false;  // WIN0 off
            const double d = y - cy;
            const int w = static_cast<int>(
                std::sqrt(std::max(0.0, radius * radius - flat * d * d)));
            if (io[0x41] != std::clamp(cx - w, 0, 240) ||
                io[0x40] != std::clamp(cx + w, 0, 240))
                return false;
        }
        return true;
    };
    constexpr int kReach = 4;  // pixels the leader and camera may be ahead
    for (const unsigned behind : {0u, 2u}) {
        const unsigned k = (type_and_size >> 16) - behind;
        const int size = (k & 0x20u) ? 32 - static_cast<int>(k & 31u)
                                     : static_cast<int>(k & 31u);
        if (size == 0) continue;
        const int radius = 5 * size;
        int nearest = 2 * kReach + 1;
        for (int dy = -kReach; dy <= kReach; ++dy) {
            for (int dx = -kReach; dx <= kReach; ++dx) {
                const int away = std::abs(dx) + std::abs(dy);
                if (away >= nearest || !rows_match(state_x + dx, state_y + dy, radius))
                    continue;
                nearest = away;
                gsr::IrisWindow& out = margins.iris;
                out.found = true;
                out.margins_only = true;
                out.cx = static_cast<float>(state_x + dx);
                // The renderer measures from pixel centres, the game from rows.
                out.cy = static_cast<float>(state_y + dy) + 0.5f;
                out.a2 = static_cast<float>(radius * radius);
                out.b2 = out.a2 / static_cast<float>(flat);
            }
        }
        if (margins.iris.found) return true;
    }
    return false;
}
