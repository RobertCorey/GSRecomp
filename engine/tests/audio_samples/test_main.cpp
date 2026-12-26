// What the player hears must have every sample: a register write in the middle
// of a group of samples makes the first ones early, and those count too.
// And a square wave must be as loud as the console's.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <vector>

#include "gba_audio.h"

namespace {
// The stereo output of a square wave over `events` groups of samples, with a
// write that changes nothing `at` cycles into each (0: none).
std::vector<std::int16_t> play(int events, std::uint32_t at) {
    gba::GbaAudio audio;
    audio.configure_stereo();
    audio.write_io16(0x084, 0x0080);   // on
    audio.write_io16(0x088, 0x0200);   // bias, 32768 samples a second
    audio.write_io16(0x080, 0xFF77);   // all four channels, both sides, loud
    audio.write_io16(0x082, 0x0002);
    audio.write_io16(0x068, 0xF080);   // half high, half low
    audio.write_io16(0x06C, 0x8600);
    std::int16_t old[4096];
    audio.tick(4096);
    while (audio.drain_stereo_fallback_samples(old, 2048) != 0) {}

    const std::uint32_t group = gba::GbaAudio::kSampleEventCycles;
    std::vector<std::int16_t> out;
    for (int i = 0; i < events; ++i) {
        audio.tick(at);
        if (at != 0) audio.write_io16(0x060, 0);   // the sweep of a silent channel
        audio.tick(group - at);
        std::int16_t some[64];
        const std::size_t n = audio.drain_stereo_fallback_samples(some, 32);
        out.insert(out.end(), some, some + n * 2);
    }
    return out;
}
}  // namespace

int main() {
#ifdef _WIN32
    _putenv_s("GBARECOMP_AUDIO_STEREO", "1");
#else
    setenv("GBARECOMP_AUDIO_STEREO", "1", 1);
#endif
    const std::vector<std::int16_t> want = play(64, 0);
    bool sounds = false;
    for (std::int16_t v : want) sounds = sounds || v != want.front();
    if (want.size() != 64u * 2u * 2u || !sounds) {
        std::fprintf(stderr, "no sound to compare: %zu values\n", want.size());
        return 1;
    }
    // The loudest square wave spans 15 of 16 steps of a quarter of the 10-bit
    // output (GBATEK, SOUNDBIAS); 48 is the scale of the 16-bit samples.
    const auto [low, high] = std::minmax_element(want.begin(), want.end());
    if (*high - *low != 15 * 16 * 48) {
        std::fprintf(stderr, "a square wave spans %d, not %d\n", *high - *low, 15 * 16 * 48);
        return 1;
    }
    for (std::uint32_t at : {100u, 512u, 600u, 1000u}) {
        const std::vector<std::int16_t> have = play(64, at);
        if (have != want) {
            std::fprintf(stderr, "a write after %u cycles changes the sound: %zu values, not %zu\n",
                         at, have.size(), want.size());
            return 1;
        }
    }
    std::puts("audio_samples_tests: PASS");
    return 0;
}
