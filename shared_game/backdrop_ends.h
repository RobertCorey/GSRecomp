#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>

#include "field_scene.h"

// A distant backdrop continued past the ends of its own picture.
//
// A layer that scrolls slower than the camera is drawn just large enough for
// the console's 240x160 screen. A wider view asks it for pixels beside or
// above its picture while the room still goes on there. The room's map holds
// nothing there (black, or the brown of an unused tile), and after a gap the
// picture of another layer: at the top of the Jupiter Lighthouse (The Lost
// Age, map 33) a strip of sea stood beside the jungle.
//
// The picture is measured in the map each frame. Its rows start where the
// layer's record says; its ends are the first columns and rows that hold only
// the empty metatile 0. Beside it, its last columns go on with the repeat they
// already have (map 33: the hills repeat every 6 columns); a picture that does
// not repeat is put beside itself. Above it plain sky goes on: a first row of
// 8 pixels that is one tile throughout. Any other top is left as it was. Below
// it the picture is mirrored.
//
// Only the rearmost layer, only one that stands still by itself, and only
// where the console's own screen lies within the picture. `records`: where
// the three layer records start in EWRAM (BG3, BG2, BG1), their size, and
// where in one the pointer to its first map cell is.
namespace gsr {
struct BackdropRecords {
    std::size_t first, bytes, grid;
};

inline bool backdrop_ends(const FieldScene& scene, SceneMargins& margins,
                          const std::uint8_t* ewram, std::size_t ewram_bytes,
                          int view_width, int view_height,
                          const BackdropRecords& records) {
    for (auto& layer : margins.layers) layer.art_box = {};
    constexpr int kSide = 128, kCell = 16;
    constexpr std::size_t kGrid = 0x10000u, kAtlas = 0x20000u;
    if (!ewram || ewram_bytes < 0x40000u || scene.video_mode != 0 ||
        (view_width <= 240 && view_height <= 160))
        return false;
    auto word = [&](std::size_t at) {
        return std::uint32_t(ewram[at]) | (std::uint32_t(ewram[at + 1]) << 8) |
               (std::uint32_t(ewram[at + 2]) << 16) | (std::uint32_t(ewram[at + 3]) << 24);
    };
    auto cell = [&](int x, int y) {
        return word(kGrid + std::size_t(y * kSide + x) * 4u) & 0xFFFu;
    };
    auto order = [&](int bg) { return scene.layers[bg].priority * 4 + bg; };
    int bg = -1;
    for (int k = 0; k < 4; ++k)
        if (scene.layers[k].enabled && (bg < 0 || order(k) > order(bg))) bg = k;
    if (bg < 1 || scene.layers[bg].affine) return false;
    auto& margin = margins.layers[bg];
    if (margin.art_repeat_x || margin.art_repeat_y || margin.rest_clip_y ||
        margin.vram_height || !margin.scroll.empty())
        return false;
    const std::size_t at = records.first + std::size_t(3 - bg) * records.bytes;
    const std::uint32_t grid = word(at + records.grid);
    if (word(at + 0x10) >= 0x10000u || word(at + 0x14) >= 0x10000u ||
        word(at + 0x18) != 0 || word(at + 0x1C) != 0 ||
        grid < 0x02010000u || grid >= 0x02020000u || (grid & 3u))
        return false;
    // Where the console shows it, the same on every row.
    auto scroll = [&](int y, int axis) {
        const std::uint8_t* io = scene.registers_for_row(y) + 0x10 + bg * 4 + axis * 2;
        return int(std::int16_t(io[0] | (io[1] << 8)));
    };
    const int left = scroll(0, 0), top = scroll(0, 1);
    for (int y = 1; y < FieldScene::kRows; ++y)
        if (scroll(y, 0) != left || scroll(y, 1) != top) return false;
    const int x_lo = left / kCell, x_hi = (left + 239) / kCell;
    const int y_lo = top / kCell, y_hi = (top + 159) / kCell;
    const int row_lo = int((grid - 0x02010000u) / 4u) / kSide;
    if (left < 0 || top < 0 || x_hi >= kSide || y_hi >= kSide || row_lo > y_lo)
        return false;
    // Rows of 8 pixels: the crow's nest's sky (The Broken Seal, map 110)
    // starts halfway down a metatile.
    auto entry = [&](std::uint32_t id, int sub) {
        const std::size_t e = kAtlas + (std::size_t(id) * 4u + std::size_t(sub)) * 2u;
        return unsigned(ewram[e]) | (unsigned(ewram[e + 1]) << 8);
    };
    auto tile = [&](int x, int y) {
        return entry(cell(x >> 1, y >> 1), (y & 1) * 2 + (x & 1));
    };
    const unsigned blank = entry(0, 0);
    const bool have_blank = entry(0, 1) == blank && entry(0, 2) == blank &&
                            entry(0, 3) == blank;
    auto one_tile = [&](int y, unsigned want) {
        for (int x = x_lo * 2; x <= x_hi * 2 + 1; ++x)
            if (tile(x, y) != want) return false;
        return true;
    };
    auto empty_row = [&](int y) { return have_blank && one_tile(y, blank); };
    int first = top / 8, end = first + 1;
    if (empty_row(first)) return false;
    while (first > row_lo * 2 && !empty_row(first - 1)) --first;
    while (end < kSide * 2 && !empty_row(end)) ++end;
    if (end * 8 < top + 160) return false;
    auto empty_column = [&](int x) {
        if (!have_blank) return false;
        for (int y = first / 2; y < (end + 1) / 2; ++y)
            if (cell(x, y)) return false;
        return true;
    };
    int from = x_lo, to = x_lo;
    while (from > 0 && !empty_column(from - 1)) --from;
    while (to < kSide && !empty_column(to)) ++to;
    if (to <= x_hi) return false;
    // The smallest repeat its end columns have, on the rows the view can
    // show. One tile in 25 may differ (map 36 of The Lost Age has nine odd tiles
    // in its mountains and the ground below). 0: they do not repeat.
    const int extra = (view_height - 160) / 2;
    const int show_lo = std::max(first / 2, (top - extra) / kCell);
    const int show_hi = std::min((end - 1) / 2, (top + 159 + extra) / kCell);
    auto odd = [&](int a, int b) {
        int n = 0;
        for (int y = show_lo; y <= show_hi; ++y) n += cell(a, y) != cell(b, y);
        return n;
    };
    auto repeat = [&](int edge, int inward) {
        for (int period = 1; period * 2 <= to - from; ++period) {
            const int allowed = period * (show_hi - show_lo + 1) / 25;
            int differ = 0;
            for (int k = 0; k < period && differ <= allowed; ++k)
                differ += odd(edge + inward * k, edge + inward * (k + period));
            if (differ <= allowed) return period;
        }
        return 0;
    };
    int step_left = repeat(from, 1), step_right = repeat(to - 1, -1);
    // An end column that is not like its copy stays out (map 212: two odd
    // tiles in the sky's first column).
    if (step_left && from < x_lo && odd(from, from + step_left)) ++from;
    if (step_right && to - 1 > x_hi && odd(to - 1, to - 1 - step_right)) --to;
    // Without a repeat it is put beside itself, if both its ends were found.
    const bool whole = from > 0 || to < kSide;
    if (!step_left && whole) step_left = to - from;
    if (!step_right && whole) step_right = to - from;
    if (margin.repeat_width || !step_left) from = -kSide;   // known already, or
    if (margin.repeat_width || !step_right) to = 2 * kSide;   // left as it was
    const bool sky_goes_on = one_tile(first, tile(x_lo * 2, first));
    margin.art_box = {from * kCell, sky_goes_on ? first * 8 : -4096, to * kCell, end * 8};
    margin.art_box_repeat = {std::max(step_left, 1) * kCell,
                             std::max(step_right, 1) * kCell};
    return true;
}
}  // namespace gsr
