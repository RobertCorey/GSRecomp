// F1 > Audio's music, effects and speech volumes (local_music_m4a.h) on the
// shared track layout, in the codegen tests' flat memory, and when a
// recording pauses with the game's song. Also the jump of a looping recording.
#include "local_music_m4a.h"
#include "loop_seam.h"
#include "stubs.h"

#include <cstdio>
#include <cstdlib>
#include <map>
#include <string>

namespace {
std::map<std::string, int> g_options;
float g_recording_gain = -1.0f;
bool g_recording_paused = false, g_plays_once = true;

void expect(bool ok, const char* message) {
    if (!ok) {
        std::fprintf(stderr, "FAIL: %s\n", message);
        std::exit(1);
    }
}
}  // namespace

namespace gbarecomp {
int game_option_get(const char* key, int fallback) {
    const auto it = g_options.find(key);
    return it == g_options.end() ? fallback : it->second;
}
bool local_music_select(unsigned track) { return track != 0; }
bool local_music_plays_once() { return g_plays_once; }
void local_music_playback(bool, bool paused, float gain, bool) {
    g_recording_paused = paused;
    g_recording_gain = gain;
}
}  // namespace gbarecomp

int main() {
    using namespace gbarecomp;
    using namespace gbarecomp::m4a_music;
    constexpr std::uint32_t kInfo = 0x02004290u, kTracks = 0x020044E0u;
    constexpr std::uint32_t kFirst = kTracks - 4u * 0x50u, kHeader = 0x02001000u;
    codegen_test::bus_reset(0x02000000u, 0x8000u);
    const Player player{kInfo, kTracks, 10u, 0x50u, 0x100u, 0x200u,
                        {0x300u, 0u, 0x302u}, {0x314u, 0u, 0x316u}};
    const Recording songs[] = {{0x02002000u, 1u, "song"}};
    Replacement music(player, songs, 1);

    // The gain the driver would store for a voice of track `index`.
    const auto gain = [&](unsigned index, std::uint32_t computed, bool left = true) {
        const GainSite& site = left ? player.left : player.right;
        const std::uint32_t track = kFirst + index * 0x50u;
        std::uint32_t decision = computed > 255u ? 0u : 1u, value = 255u;
        g_cpu.R[0] = computed;
        music.branch(site.branch_pc, track, &decision);
        if (decision != site.decision) return computed;
        music.immediate(site.movs_pc, track, &value);
        return value;
    };
    const auto set_speaker = [&](std::uint8_t priority) {
        bus_write_u32(kInfo + 0x80u, kHeader);
        bus_write_u8(kHeader + 2u, priority);
    };

    set_speaker(100);
    music.update();
    for (unsigned i = 0; i < 26; ++i)
        expect(gain(i, 200) == 200 && gain(i, 300, false) == 255,
               "full volume changed the game's own gain");

    g_options = {{"MusicVolume", 50}, {"EffectsVolume", 20}, {"SpeechVolume", 0}};
    bus_write_u8(kFirst, 0x80);                  // a sounding jingle voice
    bus_write_u8(kFirst + 25u * 0x50u, 0x80);    // a sounding effect
    music.update();
    expect(bus_read_u8(kFirst) == 0x83 && bus_read_u8(kFirst + 25u * 0x50u) == 0x83,
           "a changed volume did not reach sounding voices");
    expect(bus_read_u8(kFirst + 0x50u) == 0, "an idle track was touched");
    bus_write_u8(kFirst, 0x80);
    music.update();
    expect(bus_read_u8(kFirst) == 0x80, "an unchanged volume refreshed the voices again");

    for (unsigned i = 0; i < 26; ++i) {
        const std::uint32_t want = i < 14 ? 100 : (i == 18 || i == 19) ? 0 : 40;
        expect(gain(i, 200) == want && gain(i, 200, false) == want, "wrong volume group");
    }
    expect(gain(0, 400) == 127, "a saturated voice was not limited before scaling");
    set_speaker(90);
    expect(gain(18, 200) == 40, "the menu cursor followed the speech volume");
    expect(gain(26, 200) == 200, "memory after the tracks was taken for a voice");

    g_options["MusicMod"] = 1;
    bus_write_u32(kInfo, songs[0].header);
    bus_write_u8(kTracks, 0x80);
    bus_write_u8(kTracks + 0x13u, 64);  // unity
    music.update();
    expect(g_recording_gain == 0.5f, "a recording ignored the music volume");
    expect(gain(4, 200) == 0, "a replaced song was still heard");
    expect(gain(0, 200) == 100 && gain(25, 200) == 40, "a recording muted other players");

    // A song that ends by itself lets a play-once recording ring out; one that
    // is stopped, faded out or loaded after its end does not.
    const auto song = [&](std::uint32_t status, std::uint16_t fade = 0, bool loaded = false) {
        bus_write_u32(kInfo + 4u, status);
        bus_write_u16(kInfo + 0x24u, fade);
        bus_write_u8(kTracks, (status & 0xFFFFu) != 0 ? 0x80 : 0);
        music.update(loaded);
        return !g_recording_paused;
    };
    constexpr std::uint32_t kPlaying = 0x7Fu, kEnded = 0x80000000u;
    g_options["MusicVolume"] = 100;
    bus_write_u8(kTracks + 0x13u, 32);
    expect(song(kPlaying) && g_recording_gain == 0.5f, "a playing song's recording is silent");
    expect(song(kEnded) && song(kEnded) && g_recording_gain == 0.5f,
           "a recording was cut off, or grew loud, where its song ended");
    expect(!song(kEnded, 0, true) && !song(kEnded), "a song loaded after its end was heard");
    g_plays_once = false;
    expect(song(kPlaying) && !song(kEnded), "a looping recording went on after its song");
    g_plays_once = true;
    expect(song(kPlaying) && !song(kEnded | kPlaying) && !song(kEnded),
           "a recording went on after its song was stopped");
    expect(song(kPlaying, 4) && !song(kEnded), "a recording came back after its song faded out");
    expect(song(kPlaying) && song(kEnded), "the next song did not ring out");
    expect(song(kPlaying), "a playing song's recording is silent");
    g_options["MusicMod"] = 0;
    song(kEnded);
    g_options["MusicMod"] = 1;
    expect(!song(kEnded), "a song that ended while recordings were off was heard");
    expect(song(kPlaying) && song(kEnded), "a song after that did not ring out");
    music.header_write(player.header_store, player.info, songs[0].header, 4u);
    expect(!song(kEnded), "a new song rang out before it played");

    // A loop from 8000 back to 0: the wave stands at 8000 before the jump and at 0 after it.
    using gbarecomp::LoopSeam;
    expect(LoopSeam::frames(48000, 9000, 1000, 100000) == 480 &&
           LoopSeam::frames(48000, 9000, 8900, 100000) == 100 &&
           LoopSeam::frames(48000, 9000, 1000, 9007) == 7 &&
           LoopSeam::frames(48000, 9000, 1000, 9000) == 0, "the blend is longer than the loop or the file");
    LoopSeam seam;
    std::vector<std::int16_t> first(2 * 500, 100), pass(2 * 500, 0);
    seam.set(std::vector<std::int16_t>(2 * 480, 8000), 2);
    seam.apply(first.data(), 500);
    expect(first == std::vector<std::int16_t>(2 * 500, 100), "the first pass was changed");
    seam.jumped();
    for (std::size_t at = 0; at < 500; at += 50) seam.apply(pass.data() + 2 * at, 50);
    int before = 8000;
    for (std::size_t i = 0; i < 500; ++i) {
        expect(pass[2 * i] == pass[2 * i + 1] && before - pass[2 * i] >= 0 && before - pass[2 * i] <= 18,
               "the jump of a recording ticks");
        before = pass[2 * i];
    }
    expect(pass[2 * 479] > 0 && pass[2 * 480] == 0, "the blend has the wrong length");
    seam.clear();
    seam.jumped();
    seam.apply(first.data(), 500);
    expect(first[0] == 100, "a recording without a rest after its loop was changed");

    std::puts("m4a volume tests passed");
    return 0;
}
