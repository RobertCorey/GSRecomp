// effect_capture.cpp -- the spell-trail capture shared by both games
// (effect_capture.h). Game addresses come from effect_capture_profile().
#include "effect_capture.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <set>
#include <utility>

#include "game_exit.h"
#include "game_ram_layout.h"

namespace gsr {
namespace {

bool g_enabled = false;
CapturedEffectFrame g_pending;
EffectCanvas g_history;
std::uint32_t g_canvas = 0;
std::set<std::pair<std::uint32_t, std::uint32_t>> g_reported_unsupported;
std::uint64_t g_frame = std::numeric_limits<std::uint64_t>::max();
std::uint64_t g_last_copy_frame = 0;
struct {
    unsigned long long entries = 0, kept = 0, unsupported = 0, invalid = 0;
    unsigned long long copies = 0, clears = 0, skipped = 0;
    int max_width = 0, max_height = 0;
} g_counts;

// Func_cd260's canvas modes share the same block layout in both games.
// The mode is at +0x7780 and takes effect while +0x7824 is 1.
// Mode 1 is the plain copy followed by a fill of the canvas with the param.
constexpr std::uint32_t kCanvasModeOffset = 0x7780u;
constexpr std::uint32_t kCanvasActiveOffset = 0x7824u;
constexpr std::uint32_t kCanvasFillMode = 1u;
constexpr int kCanvasSide = 128;
constexpr std::size_t kCanvasBytes = kCanvasSide * kCanvasSide;

const EffectCaptureProfile& profile() {
    static const EffectCaptureProfile& p = effect_capture_profile();
    return p;
}

enum class Copy { None, Fade, Halve, Subtract, Add, Plain };
Copy copy_kind(std::uint32_t pc) {
    const auto& p = profile();
    if (pc == 0) return Copy::None;
    for (int i = 0; i < 2; ++i) {
        if (pc == p.copy_fade[i]) return Copy::Fade;
        if (pc == p.copy_halve[i]) return Copy::Halve;
        if (pc == p.copy_subtract[i]) return Copy::Subtract;
        if (pc == p.copy_add[i]) return Copy::Add;
    }
    return pc == p.plain_copy ? Copy::Plain : Copy::None;
}

// Gives one address per routine:
//   - a ROM address in the part copied to IWRAM becomes its IWRAM copy's, and
//   - an entry at a resident routine's Thumb stub becomes the routine's.
std::uint32_t arm_entry(std::uint32_t pc) {
    const auto& p = profile();
    if (pc >= p.iwram_image_rom && pc < p.iwram_image_rom_end)
        pc = pc - p.iwram_image_rom + 0x03000000u;
    if (p.thumb_stub)
        for (const std::uint32_t r : {p.plain_copy, p.clear_canvas, p.fill_canvas})
            if (r && pc + p.thumb_stub == r) return r;
    return pc;
}

struct Memory {
    const std::uint8_t* ewram;
    const std::uint8_t* iwram;
    const std::uint8_t* rom;
    std::size_t rom_bytes;
    const std::uint8_t* span(std::uint32_t address, std::size_t bytes) const {
        const auto within = [&](std::uint32_t base, const std::uint8_t* data,
                                std::size_t size) -> const std::uint8_t* {
            if (!data || address < base) return nullptr;
            const std::size_t offset = address - base;
            return offset <= size && bytes <= size - offset ? data + offset : nullptr;
        };
        if (auto p = within(0x02000000u, ewram, 256 * 1024)) return p;
        if (auto p = within(0x03000000u, iwram, 32 * 1024)) return p;
        return within(0x08000000u, rom, rom_bytes);
    }
    std::uint32_t word(std::uint32_t address) const {
        const auto p = span(address, 4);
        return p ? std::uint32_t(p[0]) | (std::uint32_t(p[1]) << 8) |
                       (std::uint32_t(p[2]) << 16) | (std::uint32_t(p[3]) << 24) : 0;
    }
    bool matches(std::uint32_t code, std::uint32_t source, std::size_t bytes) const {
        const auto a = span(code, bytes), b = span(source, bytes);
        return a && b && std::memcmp(a, b, bytes) == 0;
    }
};

bool stamp_operation(const Memory& memory, std::uint32_t pc, EffectSpark& stamp) {
    const auto& p = profile();
    // The three-instruction entry loads width/height from the caller's stack.
    if (!memory.matches(pc, p.header_template, 3 * 4)) return false;
    std::uint32_t at = pc + 3 * 4;
    const bool saturating = memory.matches(at, p.saturation_template, 3 * 4);
    if (saturating) at += 3 * 4;
    if (memory.matches(at, p.flip_x_template, 3 * 4)) {
        stamp.flip_x = true;
        at += 3 * 4;
    } else if (memory.matches(at, p.flip_y_template, 4 * 4)) {
        stamp.flip_y = true;
        at += 4 * 4;
    } else if (memory.matches(at, p.flip_xy_template, 3 * 4)) {
        stamp.flip_x = stamp.flip_y = true;
        at += 3 * 4;
    } else if (memory.matches(at, p.no_flip_template, 4)) {
        at += 4;
    } else return false;

    // Identify the actual byte loop, stopping at this routine's ARM return,
    // never searching a subsequent allocation. Unknown operations are refused.
    const auto kernel = saturating
        ? (stamp.flip_x ? p.add_reverse_template : p.add_template)
        : (stamp.flip_x ? p.max_reverse_template : p.max_template);
    const std::size_t kernel_bytes = saturating ? 6 * 4 : 4 * 4;
    const auto replace =
        stamp.flip_x ? p.replace_reverse_template : p.replace_template;
    bool matched = false, replaced = false;
    // Last word start in the game's IWRAM heap. An unset heap gives 0, so the
    // scan (which starts past pc + 12) does not run.
    const std::uint32_t last_word = g_game_ram_layout.iwram_heap_last >= 3u
        ? g_game_ram_layout.iwram_heap_last - 3u : 0u;
    for (; at <= last_word; at += 4) {
        if (memory.word(at) == 0xE12FFF1Eu) { // ARM BX LR
            if (matched == replaced) return false;
            stamp.blend = replaced ? EffectBlend::Replace
                : saturating ? EffectBlend::Add : EffectBlend::Maximum;
            return true;
        }
        if (memory.matches(at, kernel, kernel_bytes)) matched = true;
        if (!saturating && memory.matches(at, replace, 4 * 4)) replaced = true;
    }
    return false;
}

void capture_stamp(const Memory& memory, std::uint32_t pc, std::uint32_t caller,
                   std::uint32_t art, std::uint32_t x_word,
                   std::uint32_t y_word, std::uint32_t width,
                   std::uint32_t height, std::uint64_t frame);

}  // namespace

void effect_capture_set_enabled(bool enabled) {
    g_enabled = enabled;
    if (!enabled) { g_pending = {}; g_history = {}; g_canvas = 0; }
    static bool report_registered = false;
    if (enabled && !report_registered) {
        report_registered = true;
        gbarecomp::at_game_exit([] {
            char report[256];
            effect_capture_report(report, sizeof report);
            std::fprintf(stderr, "[gsr] host effects session: %s\n", report);
        });
    }
}
bool effect_capture_enabled() { return g_enabled; }
bool effect_capture_observes(std::uint32_t pc) {
    const auto& p = profile();
    pc = arm_entry(pc);
    const auto& heap = g_game_ram_layout;
    return (heap.iwram_heap_last >= 3u && pc >= heap.iwram_heap_first &&
            pc <= heap.iwram_heap_last - 3u) ||
           copy_kind(pc) != Copy::None ||
           (pc != 0 && (pc == p.clear_canvas || pc == p.fill_canvas));
}

void effect_capture_on_entry(std::uint32_t pc, const std::uint32_t* r,
                             const std::uint8_t* ewram, const std::uint8_t* iwram,
                             const std::uint8_t* rom, std::size_t rom_bytes,
                             std::uint64_t frame) {
    if (!g_enabled || !r || !effect_capture_observes(pc)) return;
    const auto& p = profile();
    pc = arm_entry(pc);
    const Memory memory{ewram, iwram, rom, rom_bytes};
    if (p.canvas_slot) {
        // The canvas is whatever its allocation slot currently names.
        const auto live = memory.word(p.canvas_slot);
        if (live != g_canvas || frame < g_frame) {
            g_history = {};
            g_pending = {};
            g_canvas = live;
        }
    } else if (frame < g_frame) {  // a savestate load
        g_history = {};
        g_pending = {};
        g_canvas = 0;
    }
    g_frame = frame;
    const Copy kind = copy_kind(pc);
    const bool plain_copy = kind == Copy::Plain;
    const bool step_copy = kind == Copy::Subtract || kind == Copy::Add;
    if (!p.canvas_slot && kind != Copy::None) {
        // A 16 KB copy to video memory names the canvas.
        const auto destination = plain_copy ? r[0] : step_copy ? r[2] : r[1];
        const auto bytes = step_copy ? r[3] : r[2];
        const auto source = plain_copy ? r[1] : r[0];
        if (bytes == kCanvasBytes && destination >= 0x06000000u &&
            destination <= 0x06018000u - kCanvasBytes && source != g_canvas) {
            g_history = {};
            g_pending = {};
            g_canvas = source;
        }
    }
    const auto canvas = g_canvas;
    if (canvas == 0 || (plain_copy ? r[1] : r[0]) != canvas) return;
    if (pc != 0 && (pc == p.clear_canvas || pc == p.fill_canvas)) {
        const bool clear = pc == p.clear_canvas;
        // A fill with any value replaces everything drawn so far; the
        // renderer reads a tint back from the canvas edge.
        if (r[1] == kCanvasBytes &&
            memory.matches(pc, clear ? p.clear_source : p.fill_source,
                           clear ? p.clear_bytes : p.fill_bytes)) {
            // Clearing the working canvas does not change the already
            // displayed VRAM copy. Keep that publication until the next copy.
            g_history = {};
            ++g_counts.clears;
        }
        return;
    }
    if (kind != Copy::None) {
        const auto destination = plain_copy ? r[0] : step_copy ? r[2] : r[1];
        const auto bytes = step_copy ? r[3] : r[2];
        if (bytes != kCanvasBytes || destination < 0x06000000u ||
            destination > 0x06018000u - kCanvasBytes ||
            (plain_copy && !memory.matches(pc, p.plain_copy_source, 120))) return;
        g_pending = {};
        g_pending.canvas = canvas;
        if (!g_history.pixels.empty()) {
            EffectSpark completed;
            completed.x = g_history.width / 2 - g_history.origin_x;
            completed.y = g_history.height / 2 - g_history.origin_y;
            completed.width = g_history.width;
            completed.height = g_history.height;
            completed.art_offset = 0;
            completed.blend = EffectBlend::Maximum;
            g_pending.stamps.push_back(completed);
            g_pending.artwork = g_history.pixels;
            // Publish first, then change the working copy, exactly as the game.
            if (step_copy) {
                const unsigned step = r[1] & 0xFFu;
                for (auto& pixel : g_history.pixels)
                    pixel = static_cast<std::uint8_t>(kind == Copy::Add
                        ? std::min(63u, unsigned(pixel) + step)
                        : (pixel > step ? unsigned(pixel) - step : 0u));
            } else if (!plain_copy) {
                g_history.fade(kind == Copy::Halve);
            }
        }
        // Mode 1: the plain copy is followed by a fill of the whole canvas.
        if (plain_copy) {
            const auto block = memory.word(p.canvas_block_slot);
            if (block != 0 &&
                memory.word(block + kCanvasActiveOffset) == 1u &&
                memory.word(block + kCanvasModeOffset) == kCanvasFillMode) {
                g_history = {};
                ++g_counts.clears;
            }
        }
        ++g_counts.copies;
        g_last_copy_frame = frame;
        return;
    }
    const auto stack = memory.span(r[13], 8);
    if (!stack) { ++g_counts.invalid; return; }
    capture_stamp(memory, pc, r[14], r[1], r[2], r[3], memory.word(r[13]),
                  memory.word(r[13] + 4), frame);
}

void effect_capture_skipped_spark(std::uint32_t routine, std::uint32_t canvas,
                                  std::uint32_t art, std::int32_t x,
                                  std::int32_t y, std::uint32_t width,
                                  std::uint32_t height,
                                  const std::uint8_t* ewram,
                                  const std::uint8_t* iwram,
                                  const std::uint8_t* rom,
                                  std::size_t rom_bytes, std::uint64_t frame) {
    if (!g_enabled) return;
    const auto& p = profile();
    const Memory memory{ewram, iwram, rom, rom_bytes};
    if (p.canvas_slot) {
        // Only into the canvas the capture is already following this frame.
        if (canvas == 0 || canvas != g_canvas ||
            canvas != memory.word(p.canvas_slot) || frame != g_frame) return;
    } else {
        if (frame < g_frame) return;
        // Only into the canvas the capture is already following.
        if (canvas == 0 || canvas != g_canvas) return;
        g_frame = frame;
    }
    ++g_counts.skipped;
    capture_stamp(memory, routine, 0, art, static_cast<std::uint32_t>(x),
                  static_cast<std::uint32_t>(y), width, height, frame);
}

bool effect_capture_history_read(std::uint32_t canvas, int left, int top,
                                 std::uint8_t* out) {
    if (!g_enabled || canvas == 0 || canvas != g_canvas || !out) return false;
    for (int y = 0; y < 128; ++y)
        for (int x = 0; x < 128; ++x) {
            const int hx = left + x + g_history.origin_x;
            const int hy = top + y + g_history.origin_y;
            out[y * 128 + x] = g_history.in_bounds(hx, hy)
                ? g_history.pixels[std::size_t(hy) * g_history.width + hx] : 0;
        }
    return true;
}

void effect_capture_history_paint(std::uint32_t canvas, int left, int top,
                                  int width, int height,
                                  const std::uint8_t* pixels) {
    if (!g_enabled || canvas == 0 || canvas != g_canvas || !pixels ||
        width <= 0 || height <= 0) return;
    EffectSpark painted;
    painted.width = width;
    painted.height = height;
    painted.x = left + width / 2;
    painted.y = top + height / 2;
    painted.art_offset = 0;
    painted.blend = EffectBlend::Copy;
    stamp_spark_expanding(&g_history, painted, pixels,
                          std::size_t(width) * std::size_t(height));
}

namespace {

// One piece of artwork laid side by side all across the canvas is meant to go
// on past the screen: Neptune's sea, five waves of 32 pixels, which ended in
// the open in a wider view. As soon as such a row reaches from edge to edge
// it goes on by itself, far enough for the widest view.
void continue_row(const EffectSpark& stamp, std::uint32_t pc, std::uint32_t art,
                  const std::uint8_t* pixels, std::size_t count,
                  std::uint64_t frame) {
    static struct {
        EffectSpark last;
        std::uint64_t frame = 0;
        std::uint32_t pc = 0, art = 0;
        int pieces = 0;
    } row;
    constexpr int kFurther = 72;  // canvas pixels, each side
    const bool goes_on = row.pieces > 0 && frame == row.frame && pc == row.pc && art == row.art &&
                         stamp.width == row.last.width &&
                         stamp.height == row.last.height &&
                         stamp.y == row.last.y &&
                         stamp.x == row.last.x + stamp.width;
    row.pieces = goes_on ? row.pieces + 1 : 1;
    row.last = stamp;
    row.frame = frame;
    row.pc = pc;
    row.art = art;
    const int end = stamp.x - stamp.width / 2 + stamp.width;
    const int start = end - row.pieces * stamp.width;
    if (row.pieces < 3 || start > 0 || end < kCanvasSide ||
        end - stamp.width >= kCanvasSide) return;
    for (int i = 1; (i - 1) * stamp.width < kFurther; ++i) {
        EffectSpark more = stamp;
        more.x = stamp.x + i * stamp.width;
        stamp_spark_expanding(&g_history, more, pixels, count);
        more.x = stamp.x - (row.pieces - 1 + i) * stamp.width;
        stamp_spark_expanding(&g_history, more, pixels, count);
    }
}

// The Beam of The Lost Age's monsters (Beam, Cycle Beam, Searing Beam) is four
// equal pieces of 32 pixels from the monster's mouth on, enough to leave the
// console's screen, but not a wider view. From the piece that crosses the
// canvas's edge it goes on by itself, on that side only.
void continue_beam(const EffectSpark& stamp, std::uint32_t pc, std::uint32_t art,
                   const std::uint8_t* pixels, std::size_t count,
                   std::uint64_t frame) {
    static struct {
        EffectSpark last;
        std::uint64_t frame = 0;
        std::uint32_t pc = 0, art = 0;
        int pieces = 0, step = 0;
    } beam;
    constexpr int kPiece = 32;
    constexpr int kFurther = 72;  // canvas pixels
    const int step = stamp.x - beam.last.x;
    // The console may show a frame while the pieces are being drawn.
    const bool goes_on = beam.pieces > 0 && frame - beam.frame <= 1 && pc == beam.pc &&
                         art == beam.art && stamp.width == kPiece &&
                         stamp.height == kPiece && stamp.y == beam.last.y &&
                         std::abs(step) == kPiece &&
                         (beam.pieces == 1 || step == beam.step);
    beam.pieces = goes_on ? beam.pieces + 1 : 1;
    beam.step = goes_on ? step : 0;
    beam.last = stamp;
    beam.frame = frame;
    beam.pc = pc;
    beam.art = art;
    const int start = stamp.x - kPiece / 2, end = start + kPiece;
    if (beam.pieces < 3 || (step > 0 ? end < kCanvasSide : start > 0)) return;
    EffectSpark more = stamp;
    for (more.x += step; more.x > -kFurther - kPiece &&
                         more.x < kCanvasSide + kFurther + kPiece; more.x += step)
        stamp_spark_expanding(&g_history, more, pixels, count);
}

// Storm Blessing is one picture of a bolt, from its user past the far edge of
// the console's screen, where it ends in a straight cut. Beside the console's
// picture the bolt goes on with its own mirror image, whose first column is
// the last one's neighbour.
void continue_bolt(const EffectSpark& stamp, const std::uint8_t* pixels,
                   std::size_t count) {
    constexpr int kWidth = 72, kHeight = 62;  // no other artwork has this size
    if (stamp.width != kWidth || stamp.height != kHeight ||
        count < std::size_t(kWidth) * kHeight) return;
    int lit[2] = {0, 0};  // of the outermost columns, as drawn
    for (int y = 0; y < kHeight; ++y) {
        lit[stamp.flip_x ? 1 : 0] += pixels[y * kWidth] != 0;
        lit[stamp.flip_x ? 0 : 1] += pixels[y * kWidth + kWidth - 1] != 0;
    }
    EffectSpark more = stamp;
    more.flip_x = !stamp.flip_x;
    more.x += lit[1] > lit[0] ? kWidth : -kWidth;
    stamp_spark_expanding(&g_history, more, pixels, count);
}

// Twin Shear's two blades are pictures of half the console's screen, one over
// the other, cut off straight at its sides. Beside it each edge column goes on
// outwards, moving up or down as the last columns inside do.
void continue_blades(const EffectSpark& stamp, const std::uint8_t* pixels,
                     std::size_t count) {
    constexpr int kWidth = 120, kHeight = 60, kFurther = 72, kBack = 8;
    if (stamp.width != kWidth || stamp.height != kHeight || stamp.x != kWidth / 2 ||
        count < std::size_t(kWidth) * kHeight) return;
    for (const int out : {-1, 1}) {
        const int edge = out < 0 ? 0 : kWidth - 1;
        const auto lit = [&](int x, int y) {
            return y >= 0 && y < kHeight && pixels[y * kWidth + x] != 0;
        };
        int slope = 0, best = kHeight + 1, any = 0;  // rows in kBack columns
        for (int i = 0; i <= 2 * kBack; ++i) {
            const int s = i % 2 ? (i + 1) / 2 : -i / 2;  // the flattest first
            int off = 0;
            for (int y = std::max(0, -s); y < kHeight - std::max(0, s); ++y)
                off += lit(edge, y) != lit(edge - out * kBack, y + s);
            if (off < best) best = off, slope = -s;
        }
        for (int y = 0; y < kHeight; ++y) any += lit(edge, y);
        if (!any) continue;
        std::vector<std::uint8_t> more(std::size_t(kFurther) * kHeight, 0);
        for (int k = 1; k <= kFurther; ++k) {
            const int x = out < 0 ? kFurther - k : k - 1;
            for (int y = 0; y < kHeight; ++y) {
                const int from = y - slope * k / kBack;
                if (from >= 0 && from < kHeight)
                    more[std::size_t(y) * kFurther + x] = pixels[from * kWidth + edge];
            }
        }
        EffectSpark side = stamp;
        side.width = kFurther;
        side.x += (stamp.flip_x ? -out : out) * (kWidth + kFurther) / 2;
        stamp_spark_expanding(&g_history, side, more.data(), more.size());
    }
}

// Daedalus's rockets stop dead once they are off the screen, and go on
// smoking: every frame another puff on the same spot, where the console never
// showed it. In a wider view a column of smoke stood there until the summon
// was over. True for a stamp whose middle
// lies beside the canvas, on a spot that held more in the frame before
// than anything that moves leaves behind.
bool piles_up(const EffectSpark& stamp, std::uint64_t frame) {
    constexpr int kPile = 4;  // the puffs rise by up to 3 pixels
    static std::vector<std::pair<int, int>> before, now;
    static std::uint64_t at = 0;
    if (frame != at) {
        before.swap(now);
        now.clear();
        if (frame != at + 1) before.clear();
        at = frame;
    }
    if (stamp.x >= 0 && stamp.x < kCanvasSide) return false;
    now.emplace_back(stamp.x, stamp.y);
    int here = 0;
    for (const auto& [x, y] : before)
        here += std::abs(x - stamp.x) <= 1 && std::abs(y - stamp.y) <= 3;
    return here >= kPile;
}

void capture_stamp(const Memory& memory, std::uint32_t pc, std::uint32_t caller,
                   std::uint32_t art, std::uint32_t x_word,
                   std::uint32_t y_word, std::uint32_t width,
                   std::uint32_t height, std::uint64_t frame) {
    const auto& p = profile();
    bool by_stub = false;
    if (p.stamp_slot) {
        // Read LIVE pointers: the previous presented frame may belong to a
        // different spell, or a savestate may have replaced the whole
        // allocation.
        if (pc != memory.word(p.stamp_slot) && pc != memory.word(p.stamp_slot + 4))
            return;
    } else if (!memory.matches(pc, p.header_template, 3 * 4)) {
        // Known by its own LIVE bytes, entered at its Thumb stub or at the
        // ARM code after it.
        if (!p.thumb_stub ||
            !memory.matches(pc + p.thumb_stub, p.header_template, 3 * 4)) return;
        pc += p.thumb_stub;
        by_stub = true;
    }
    // The stub runs on into the ARM code, so one call is seen at both. Taken
    // twice, sparks that add up were twice as bright beside the console's
    // picture as in it.
    static struct { std::uint32_t pc, art, x, y; std::uint64_t frame; } stub{};
    if (by_stub) {
        stub = {pc, art, x_word, y_word, frame};
    } else {
        const bool seen = stub.pc == pc && stub.art == art && stub.x == x_word &&
                          stub.y == y_word && stub.frame == frame;
        stub = {};
        if (seen) return;
    }
    ++g_counts.entries;
    EffectSpark stamp;
    if (!stamp_operation(memory, pc, stamp)) {
        ++g_counts.unsupported;
        if (g_reported_unsupported.emplace(pc, caller).second) {
            std::fprintf(stderr,
                "[gsr] host effects: unsupported stamp pc=0x%08X caller=0x%08X "
                "width=%u height=%u frame=%llu\n", pc, caller, width, height,
                static_cast<unsigned long long>(frame));
        }
        return;
    }
    const auto count = std::uint64_t(width) * height;
    const auto pixels = count <= std::numeric_limits<std::size_t>::max()
        ? memory.span(art, static_cast<std::size_t>(count)) : nullptr;
    if (!pixels || width == 0 || height == 0 ||
        width > std::uint32_t(std::numeric_limits<int>::max()) ||
        height > std::uint32_t(std::numeric_limits<int>::max())) {
        ++g_counts.invalid;
        return;
    }
    const std::int64_t x = static_cast<std::int32_t>(x_word);
    const std::int64_t y = static_cast<std::int32_t>(y_word);
    if (x + width > std::numeric_limits<int>::max() ||
        y + height > std::numeric_limits<int>::max()) {
        ++g_counts.invalid;
        return;
    }
    stamp.width = static_cast<int>(width);
    stamp.height = static_cast<int>(height);
    stamp.x = static_cast<int>(x + width / 2);
    stamp.y = static_cast<int>(y + height / 2);
    stamp.art_offset = 0;
    if (piles_up(stamp, frame)) return;
    stamp_spark_expanding(&g_history, stamp, pixels, static_cast<std::size_t>(count));
    ++g_counts.kept;
    continue_row(stamp, pc, art, pixels, static_cast<std::size_t>(count), frame);
    continue_beam(stamp, pc, art, pixels, static_cast<std::size_t>(count), frame);
    continue_bolt(stamp, pixels, static_cast<std::size_t>(count));
    continue_blades(stamp, pixels, static_cast<std::size_t>(count));
    g_counts.max_width = std::max(g_counts.max_width, stamp.width);
    g_counts.max_height = std::max(g_counts.max_height, stamp.height);
}

}  // namespace

std::uint64_t effect_capture_last_copy_frame() { return g_last_copy_frame; }

CapturedEffectFrame effect_capture_take() {
    // VBlank/presentation frequency does not define the effect's lifetime.
    // A frame with no display copy must keep showing the preceding copy.
    return g_pending;
}
void effect_capture_report(char* out, std::size_t bytes) {
    if (!out || !bytes) return;
    std::snprintf(out, bytes,
        "stamp entries %llu, captured %llu, largest width/height %d/%d, "
        "unsupported operation %llu, invalid source/size %llu, copies %llu, clears %llu, "
        "skipped sparks added %llu",
        g_counts.entries, g_counts.kept, g_counts.max_width, g_counts.max_height,
        g_counts.unsupported, g_counts.invalid, g_counts.copies, g_counts.clears,
        g_counts.skipped);
}

}  // namespace gsr
