// Reveal's circle, continued into the widened view's margins.
//
// The console shows the circle on its own 240x160 picture only. Near a room's
// edge a wide view shows the leader outside that picture: the circle was cut
// off there, and the leader stood in the dark, unseen.
//
// Both games draw it as window effect 8 of the effect block they also use for
// the wipes:
//   - Type s16 +0x528, size k u16 +0x52A: 0..31, or with bit 5 set counting
//     down from 32. Reveal opens to 18 and stays there.
//   - Centre s32 +0x52C and +0x530 (16.16, in the room), less the camera in
//     whole pixels, and 16 up.
//   - Row y's half-width is sqrt((5k)^2 - 1.5 (y - cy)^2), cut to whole
//     pixels, and both edges move out together by a ripple of up to 4 pixels,
//     two of its 32 steps a row and one a frame.
// Memory can be a frame ahead of the rows on screen, so the nearest size,
// centre and ripple that give the rows' exact edges are used. Without such a
// match the circle is drawn where memory has it.
#pragma once

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdlib>

#include "field_scene.h"

namespace gsr {

// The renderer's shader has the same formula (iris_inside).
inline int reveal_ripple(int step) {
    return static_cast<int>(4.0 * std::sin((step & 31) * 3.14159265358979 / 16.0));
}

inline bool reveal_window(const FieldScene& scene, IrisWindow& out,
                          int centre_x, int centre_y, unsigned size_step) {
    // The rows themselves say whether Reveal is on: everything inside the
    // window, the text alone outside.
    const std::uint8_t* first = scene.registers_for_row(0);
    if ((first[0] & 7u) != 0u || (first[1] & 0x60u) != 0x60u ||
        first[0x48] != 0x3Fu || first[0x4A] != 0x01u)
        return false;
    const auto size_at = [&](unsigned behind) {
        const unsigned k = size_step - behind;
        return (k & 0x20u) ? 32 - static_cast<int>(k & 31u)
                           : static_cast<int>(k & 31u);
    };
    const auto rows_match = [&](int cx, int cy, int radius, int phase) {
        for (int y = 0; y < FieldScene::kRows; ++y) {
            const std::uint8_t* io = scene.registers_for_row(y);
            const double d = y - cy;
            int w = static_cast<int>(
                std::sqrt(std::max(0.0, radius * radius - 1.5 * d * d)));
            int left = cx - w, right = cx + w;
            if (left < right) {
                const int out_by = reveal_ripple(2 * (y - cy) + phase);
                left -= out_by;
                right += out_by;
                if (left >= right) left = right = 240;
            }
            if (io[0x41] != std::clamp(left, 0, 240) ||
                io[0x40] != std::clamp(right, 0, 240))
                return false;
        }
        return true;
    };
    int cx = centre_x, cy = centre_y, radius = 5 * size_at(0), phase = 0;
    constexpr int kReach = 4;  // pixels the camera may be ahead
    int nearest = 2 * kReach + 1;
    for (unsigned behind = 0; behind < 3; ++behind) {
        if (size_step < behind) break;
        for (int dy = -kReach; dy <= kReach; ++dy) {
            for (int dx = -kReach; dx <= kReach; ++dx) {
                const int away = std::abs(dx) + std::abs(dy);
                if (away >= nearest) continue;
                for (int p = 0; p < 32; ++p) {
                    if (!rows_match(centre_x + dx, centre_y + dy,
                                    5 * size_at(behind), p))
                        continue;
                    nearest = away;
                    cx = centre_x + dx;
                    cy = centre_y + dy;
                    radius = 5 * size_at(behind);
                    phase = p;
                    break;
                }
            }
        }
    }
    if (radius == 0) return false;
    out.found = true;
    out.margins_only = true;
    out.ripple = phase;
    out.cx = static_cast<float>(cx);
    out.cy = static_cast<float>(cy);
    out.a2 = static_cast<float>(radius * radius);
    out.b2 = out.a2 / 1.5f;
    return true;
}

}  // namespace gsr
