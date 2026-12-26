// The New Game questions of both games, pressed at random: whatever is pressed,
// the answers are ones the game can start with and the questions can be
// finished. No ROM.
#include "../../../shared_game/new_game_flow.h"

#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <random>
#include <set>

namespace {

using namespace gsr::new_game;
constexpr std::uint16_t kA = 1, kB = 2, kStart = 8, kRight = 0x10, kLeft = 0x20, kUp = 0x40, kDown = 0x80;

int g_failed = 0;
void check(bool ok, const char* what, unsigned run) {
    if (ok) return;
    if (++g_failed <= 10) std::fprintf(stderr, "FAIL run %u: %s\n", run, what);
}

Options options(bool lost_age, bool transferred, bool seamless) {
    Options o;
    o.extras = true;
    o.extras_seamless = !lost_age;
    o.seamless = seamless;
    o.transferred = transferred;
    o.challenge_sizes = lost_age ? 4 : 3;
    for (unsigned id = 0; id < (lost_age ? 8u : 4u); ++id) o.heroes.push_back(id);
    o.fresh_seed = [] { return 12345u; };
    return o;
}

// Goes to the row whose label is `label` and presses A.
void pick(Flow& f, const char* label) {
    const View v = f.view();
    for (std::size_t i = 0; i < v.rows.size(); ++i) {
        if (v.rows[i].label != label) continue;
        while (f.view().cursor != static_cast<int>(i)) f.keys(kDown);
        return f.keys(kA);
    }
    std::fprintf(stderr, "FAIL no row \"%s\" under \"%s\"\n", label, v.title.c_str());
    std::exit(1);
}

void answers_can_be_played(const Flow& f, const Options& o, unsigned run) {
    const auto& ch = f.result().challenge;
    check(ch.size >= 0 && ch.size <= o.challenge_sizes, "more heroes chosen than a challenge has", run);
    std::set<int> seen;
    for (int i = 0; i < ch.size && i < gsr::challenge::kMaxPicks; ++i) seen.insert(ch.picks[static_cast<std::size_t>(i)]);
    check(static_cast<int>(seen.size()) == ch.size, "a hero is chosen twice", run);
    check(gsr::challenge::decode(gsr::challenge::encode(ch).data()).size == ch.size, "the save cannot hold the challenge", run);
    if (o.transferred) check(!f.result().any_random() && ch.size == 0, "transferred data with a random or challenge run", run);
}

// Back into the heroes of a finished choice, then another hero.
void another_hero() {
    Flow f;
    f.open(options(false, false, false));
    pick(f, "Normal");
    pick(f, "Continue");
    pick(f, "Solo");
    pick(f, "0");
    check(f.stage() == Stage::Extras, "a solo run is not ready after one hero", 0);
    f.keys(kB);
    check(f.stage() == Stage::Picks, "Back does not lead to the heroes", 0);
    pick(f, "1");
    check(f.stage() == Stage::Extras, "Back, then another hero: the questions do not go on", 0);
    check(f.result().challenge.size == 1 && f.result().challenge.picks[0] == 1, "a solo run without exactly the hero chosen last", 0);
}

// A challenge stays in The Broken Seal, also when Seamless Mode was on before.
void challenge_is_not_seamless() {
    Flow f;
    f.open(options(false, false, true));
    pick(f, "Normal");
    pick(f, "Continue");
    pick(f, "Solo");
    pick(f, "0");
    check(f.view().rows[0].box == 0, "Seamless Mode is ticked for a challenge run", 0);
    f.keys(kA);
    check(f.view().rows[0].box == 0, "Seamless Mode can be ticked for a challenge run", 0);
    pick(f, "Continue");
    pick(f, "Off");
    check(!f.is_open() && !f.result().seamless, "a challenge run starts with Seamless Mode", 0);
    // Without the challenge after all, the setting is as it was.
    f.open(options(false, false, true));
    pick(f, "Normal");
    pick(f, "Continue");
    pick(f, "Solo");
    pick(f, "0");
    f.keys(kB);
    while (f.stage() != Stage::Challenge) f.keys(kB);
    pick(f, "No");
    pick(f, "Continue");
    pick(f, "Off");
    check(!f.is_open() && f.result().seamless, "Back from a challenge loses Seamless Mode", 0);
}

void at_random() {
    constexpr std::uint16_t kKeys[] = {kA, kA, kA, kB, kStart, kUp, kDown, kDown, kLeft, kRight};
    for (unsigned run = 1; run <= 4000; ++run) {
        std::mt19937 random(run);
        const Options o = options(run & 1u, (run & 6u) == 6u, run & 8u);
        Flow f;
        f.open(o);
        for (int n = 0; n < 300 && f.is_open(); ++n) {
            f.keys(kKeys[random() % std::size(kKeys)]);
            answers_can_be_played(f, o, run);
            const View v = f.view();
            check(v.entry || (v.cursor >= 0 && v.cursor < static_cast<int>(v.rows.size())) || !f.is_open(), "the cursor is on no row", run);
        }
        // Whoever stops playing about gets through: out of the letters by B, else down to a row and A.
        for (int n = 0; n < 2000 && f.is_open(); ++n) {
            if (f.stage() == Stage::CodeEntry) { f.keys(kB); continue; }
            if (f.stage() == Stage::Code) { while (f.view().cursor != 0) f.keys(kUp); f.keys(kA); continue; }
            if (f.stage() == Stage::Randomize || f.stage() == Stage::Extras) { f.keys(kStart); continue; }
            if (f.stage() == Stage::FairPlay) { while (f.view().cursor + 1 != static_cast<int>(f.view().rows.size())) f.keys(kDown); }
            else if (random() % 2u) f.keys(kDown);
            f.keys(kA);
        }
        check(!f.is_open(), "the questions cannot be finished", run);
        answers_can_be_played(f, o, run);
        const Result& r = f.result();
        check(!(r.seamless && r.challenge.size > 0), "a challenge run with Seamless Mode", run);
        // The seed shown stands for the same run on a friend's computer.
        gsr::run_code::Run back;
        Result other;
        check(gsr::run_code::decode(gsr::run_code::encode(r.run()), &back), "the run's code is not accepted", run);
        other.take(back);
        check(gsr::run_code::encode(other.run()) == gsr::run_code::encode(r.run()), "the run's code gives another run", run);
    }
}

}  // namespace

int main() {
    another_hero();
    challenge_is_not_seamless();
    at_random();
    if (g_failed) std::fprintf(stderr, "%d failed\n", g_failed);
    else std::puts("New Game questions: ok");
    return g_failed != 0;
}
