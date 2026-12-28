// What a new game's choices must keep, whatever is pressed. No ROM needed.
//   - The bytes that carry a run in the save file, and the run code that
//     friends share, give back exactly what went in, and damage is noticed.
//   - The New Game questions, answered by 200,000 random presses, never lead
//     to a choice nobody made (a Solo run with two heroes) or a dead end.
#include <array>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <random>
#include <string>
#include <vector>

#include "challenge_format.h"
#include "new_game_flow.h"
#include "random_psynergy_format.h"
#include "random_weapons_format.h"
#include "run_code.h"

namespace {

namespace ch = gsr::challenge;
namespace ng = gsr::new_game;
namespace rc = gsr::run_code;
namespace rp = gsr::random_psynergy;
namespace rw = gsr::random_weapons;

std::mt19937 rng(20261226);
unsigned below(unsigned n) { return static_cast<unsigned>(rng() % n); }
bool coin() { return (rng() & 1u) != 0; }
std::uint32_t some_seed() { return 1u + below(rc::kSeedBits); }

int failures = 0;
void require(bool condition, const std::string& message) {
    if (condition) return;
    if (++failures <= 10) std::fprintf(stderr, "FAILED: %s\n", message.c_str());
}

bool same(const rw::Config& a, const rw::Config& b) {
    return a.seed == b.seed && a.scaling == b.scaling && a.armour == b.armour && a.weapons == b.weapons;
}
bool same(const rc::Run& a, const rc::Run& b) {
    return a.seed == b.seed && a.choices == b.choices && a.pooled_loot == b.pooled_loot &&
           a.regional_artifacts == b.regional_artifacts;
}

void save_bytes() {
    for (int n = 0; n < 20000; ++n) {
        rp::Config c;
        c.seed = some_seed();
        for (bool* b : {&c.psynergy, &c.fair_psynergy, &c.treasure, &c.bargains, &c.coins, &c.scaled, &c.weapon_finds,
                        &c.armour_finds, &c.fair_items, &c.fair_coins, &c.fair_shops, &c.enemy_skills, &c.by_class,
                        &c.djinn, &c.pooled_loot})
            *b = coin();
        c.regional_artifacts = c.pooled_loot && coin();
        auto run = rp::encode(c);
        require(rp::decode(run.data()) == c, "a run's save bytes read back as another run");
        run[below(8)] ^= static_cast<std::uint8_t>(1u << below(8));
        require(rp::decode(run.data()) == rp::Config{}, "a run's damaged save bytes are taken for a run");

        const rw::Config w{some_seed(), coin(), coin(), coin()};
        auto equipment = rw::encode(w);
        require(same(rw::decode(equipment.data()), w), "shuffled stats' save bytes read back as others");
        equipment[below(8)] ^= static_cast<std::uint8_t>(1u << below(8));
        require(rw::decode(equipment.data()).seed == 0, "shuffled stats' damaged save bytes are taken for good ones");

        ch::Config party;
        std::array<std::uint8_t, 8> heroes{0, 1, 2, 3, 4, 5, 6, 7};
        std::shuffle(heroes.begin(), heroes.end(), rng);
        party.size = 1 + static_cast<int>(below(4));
        for (int i = 0; i < party.size; ++i) party.picks[static_cast<std::size_t>(i)] = heroes[static_cast<std::size_t>(i)];
        auto picks = ch::encode(party);
        const auto back = ch::decode(picks.data());
        require(back.size == party.size && back.picks == party.picks, "a challenge's save bytes read back as another party");
        picks[below(4)] ^= static_cast<std::uint8_t>(1u << below(8));
        require(ch::decode(picks.data()).size == 0, "a challenge's damaged save bytes are taken for a party");
    }
    const std::uint8_t none[8] = {};
    require(rp::decode(none) == rp::Config{} && rw::decode(none).seed == 0 && ch::decode(none).size == 0,
            "an ordinary save file is taken for a run");
}

void run_codes() {
    for (int n = 0; n < 20000; ++n) {
        rc::Run r{some_seed(), static_cast<std::uint16_t>(rng() & rc::kChoiceBits), coin(), false, false};
        r.regional_artifacts = r.pooled_loot && coin();
        const std::string code = rc::encode(r);
        rc::Run back;
        require(rc::decode_typed(rc::spaced(code), &back) && same(back, r), "run code " + code + " gives another run");
        std::string lower;
        for (const char c : code) lower += static_cast<char>(c >= 'A' && c <= 'Z' ? c - 'A' + 'a' : c);
        require(rc::decode_typed(lower, &back) && same(back, r), "run code " + code + " is refused in small letters");
    }
}

ng::Options options(bool lost_age) {
    ng::Options o;
    o.items_and_coins = true;
    o.extras = true;
    o.extras_seamless = !lost_age;
    o.seamless = !lost_age && coin();
    o.autosave = coin();
    o.challenge_sizes = lost_age ? 4 : 3;
    o.transferred = lost_age && below(4) == 0;
    for (unsigned id = 0; id < (lost_age ? 8u : 4u); ++id) o.heroes.push_back(id);
    o.fresh_seed = some_seed;
    return o;
}

// The run the answers stand for must survive the save file and the run code.
void finished(const ng::Flow& flow, bool transferred, int wanted) {
    const ng::Result& r = flow.result();
    require(r.challenge.size == wanted, "a challenge for " + std::to_string(wanted) + " began with " +
                                            std::to_string(r.challenge.size) + " heroes");
    for (int i = 0; i < r.challenge.size && i < ch::kMaxPicks; ++i)
        for (int j = 0; j < i; ++j)
            require(r.challenge.picks[static_cast<std::size_t>(i)] != r.challenge.picks[static_cast<std::size_t>(j)],
                    "a challenge holds the same hero twice");
    require(!transferred || (r.challenge.size == 0 && !r.any_random()), "a file from Golden Sun was randomized or got a challenge");
    const auto config = r.psynergy_config(r.difficulty >= ng::kScaled);
    require(config.seed == 0 || rp::decode(rp::encode(config).data()) == config, "a chosen run is not what its save file holds");
    require(same(rw::decode(rw::encode(r.equipment_config()).data()), r.equipment_config()),
            "the chosen stat shuffle is not what its save file holds");
    if (!r.any_random()) return;
    rc::Run typed;
    ng::Result friends;
    require(rc::decode(rc::encode(r.run()), &typed), "the code shown for a run is refused");
    friends.take(typed);
    require(friends.psynergy_config(false) == r.psynergy_config(false), "a friend who types the code gets another run");
    require(same(friends.equipment_config(), r.equipment_config()), "a friend who types the code gets other stats");
}

void questions() {
    int done = 0;
    for (int n = 0; n < 4000; ++n) {
        const bool lost_age = coin();
        const ng::Options o = options(lost_age);
        ng::Flow flow;
        flow.open(o);
        int wanted = 0;
        const auto press = [&](std::uint16_t key) {
            if (flow.stage() == ng::Stage::Challenge && key == 1) wanted = o.transferred ? 0 : flow.view().cursor;
            if (flow.stage() == ng::Stage::Challenge && key == 1 && o.transferred && flow.view().cursor) return;
            const auto before = flow.stage();
            flow.keys(key);
            // A code leads straight to the challenge question.
            require(flow.result().challenge.size >= 0 && flow.result().challenge.size <= std::max(wanted, 0),
                    "with " + std::to_string(wanted) + " heroes wanted, " + std::to_string(flow.result().challenge.size) +
                        " are picked");
            require(!flow.is_open() || before == ng::Stage::Done || flow.stage() == ng::Stage::CodeEntry ||
                        !flow.view().rows.empty(),
                    "a question without an answer");
        };
        for (int k = 0; k < 50 && flow.is_open() && !failures; ++k) {
            static constexpr std::uint16_t kKeys[] = {1, 1, 1, 1, 2, 8, 0x80, 0x80, 0x40, 0x10};
            press(kKeys[below(10)]);
        }
        // From wherever that led, a player who only goes on gets to the game.
        for (int k = 0; k < 400 && flow.is_open() && !failures; ++k) {
            const auto stage = flow.stage();
            const auto v = flow.view();
            if (stage == ng::Stage::CodeEntry) { press(2); continue; }
            const bool list = stage == ng::Stage::Randomize || stage == ng::Stage::Extras || stage == ng::Stage::FairPlay;
            if (list && v.cursor != static_cast<int>(v.rows.size()) - 1) { press(0x40); continue; }
            if (stage == ng::Stage::Code && v.cursor != 0) { press(0x40); continue; }
            if (stage == ng::Stage::Picks) press(0x80);
            if (stage == ng::Stage::Challenge && o.transferred && v.cursor) { press(0x40); continue; }
            press(1);
        }
        require(!flow.is_open(), "the questions never end: \"" + flow.view().title + "\"");
        if (failures) return;
        finished(flow, o.transferred, wanted);
        ++done;
    }
    std::printf("%d new games answered at random.\n", done);
}

}  // namespace

int main() {
    save_bytes();
    run_codes();
    questions();
    if (failures) return 1;
    std::printf("The save bytes, run codes and New Game questions keep their promises.\n");
}
