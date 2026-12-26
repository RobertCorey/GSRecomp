// Which side of the screen a sprite is on. The console keeps 9 bits of X, so
// 256..511 is either left of the screen or, in a wider view, past its right
// edge; field_scene.cpp decides by where the sprite was a frame earlier.
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>

#include "field/field_game_profile.h"
#include "field/field_scene.h"

namespace gsr {
const FieldGameProfile& field_game_profile() {
    static const FieldGameProfile profile = [] {
        FieldGameProfile p{};
        p.expanded_extra_x = 120;
        return p;
    }();
    return profile;
}
}  // namespace gsr

namespace {
// One battle sprite (64x64, turned, double size) at this raw X; where it is.
int side(std::uint64_t frame, unsigned raw_x) {
    static std::array<std::uint8_t, 0x400> io{}, oam{}, pal{};
    for (std::size_t i = 0; i < 128; ++i) oam[i * 8 + 1] = 2;  // hidden
    const unsigned a0 = 20u | 0x2300u, a1 = raw_x | 0xC000u, a2 = 520u | 0x800u;
    const unsigned word[3] = {a0, a1, a2};
    for (int k = 0; k < 3; ++k) {
        oam[k * 2] = static_cast<std::uint8_t>(word[k]);
        oam[k * 2 + 1] = static_cast<std::uint8_t>(word[k] >> 8);
    }
    static gsr::FieldScene scene;
    gsr::field_scene_capture(&scene, frame, io.data(), oam.data(), pal.data(),
                             nullptr, nullptr, nullptr, nullptr);
    return scene.objects[0].x;
}

void expect(const char* what, int got, int wanted) {
    if (got == wanted) return;
    std::fprintf(stderr, "%s: x %d, expected %d\n", what, got, wanted);
    std::exit(1);
}
}  // namespace

int main() {
    // A battler running off to the right stays on the right.
    std::uint64_t f = 100;
    for (unsigned x = 230; x <= 370; x += 10)
        expect("a battler running off to the right", side(f++, x), static_cast<int>(x));
    // A battle's opening cuts to another camera: Mia, on the right before,
    // comes in from the left.
    f = 200;
    expect("before the cut", side(f++, 207), 207);
    for (unsigned x = 446; x < 512; x += 5)
        expect("after the cut", side(f++, x), static_cast<int>(x) - 512);
    expect("on the screen", side(f++, 2), 2);
    std::puts("field_scene_tests: PASS");
    return 0;
}
