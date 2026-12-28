// Random Psynergy and Random Djinn over many seeds, with the games' own class
// and enemy tables: whatever the seed, the puzzles can be solved and every
// Djinni can be found. Reads the player's ROM files:
//   mode_plans_test tbs|tla ROM [SEEDS]
// The rules:
//   1. Somebody who has joined knows each Psynergy that opens puzzles, from
//      the level they join at; by class it does not depend on their class.
//      Which Psynergy that is comes from the games' own room code (kPuzzles):
//      each is one of these, or never taught by a class, but by the story or an
//      item, and those stay (rule 2 and mode_seeds_test).
//   2. In the hero's own 32 places, at any level and in any class, stand what
//      the story and items teach, the puzzle Psynergy and what was learned
//      last, once each; only when it is too much, what was learned first
//      makes room.
//   3. Everything learned is a spell a class teaches, or an enemy's skill when
//      that is chosen, once each, at a level a hero can reach.
//   4. Fair Play: somebody from the first scene heals at the usual level.
//   5. Every place that hands out a Djinni gives another one of the same
//      set, and all are found once, in whatever order the places are visited,
//      also when some are owned already.
//   6. A Djinni that is fought is as strong as the place's own: the same level,
//      HP, PP, stats, coins and experience, whatever element comes. When the
//      fight is over the ROM is as it was.
//   7. The same seed gives the same run.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <set>
#include <span>
#include <string>
#include <vector>

#include "runtime.h"
#include "random_djinn.h"
#include "../../src/random_djinn_tbs.h"
#include "../../../The Lost Age/src/random_psynergy_tla.h"

// The USA/Europe ROMs: every address is its own.
namespace gs {
std::uint32_t rom(std::uint32_t usa) { return usa; }
std::uint32_t ram(std::uint32_t usa) { return usa; }
std::uint32_t text(std::uint32_t usa) { return usa; }
std::uint32_t ovl(const char*, std::uint32_t usa) { return usa; }
bool romhack() { return false; }
}  // namespace gs

namespace rp = gsr::random_psynergy;
namespace rd = gsr::random_djinn;

namespace {

int failures = 0;
unsigned seed_now = 0, choice_now = 0;
void require(bool condition, const std::string& message) {
    if (condition) return;
    if (++failures <= 10) std::fprintf(stderr, "FAILED: seed %u, choices %X: %s\n", seed_now, choice_now, message.c_str());
}

// The Lost Age's places, as rp_game() and rd_game() in tla_new_game.cpp have
// them (that file cannot be compiled alone). The rules themselves are the
// game's own: random_psynergy_tla.h.
const rp::Game& lost_age() {
    static const rp::Game g{0x02000030u, 0x02000520u, 0x14Cu, 0x080AF4E4u, 0x080B2364u, {0x080C15F4u, rp::tla::kClasses, true, rp::tla::kClasses},
                            8, rp::tla::kJoinLevels, rp::tla::kKeys, rp::tla::kKeyCount, rp::tla::kStarters, {0x080B9E7Cu, 0x17B, 0x4Cu, 0x2Eu},
                            {0x080B7C14u, 12u, 0x2DFu}, 0x080AF43Cu, {}, 0, 0, {}, 0, {}};
    return g;
}
const rd::Game& lost_age_djinn() {
    static const std::vector<rd::Djinni> djinn = [] {
        std::vector<rd::Djinni> out;
        for (std::uint8_t e = 0; e < 4; ++e)
            for (std::uint8_t i = 7; i <= 17; ++i) out.push_back({e, i});
        return out;
    }();
    static const rd::Game g{&lost_age(), 0, 0, 0, 0, 0, 0, 0, 0x02000520u, 0x14Cu, 8, djinn.data(),
                            static_cast<int>(djinn.size()), 0, 0, 0, 0, {}, 0x080CA1A4u, 0x080D2BC6u, 0, false,
                            0x02000494u, 0x080EDACCu, 0x0812CE7Cu, 24u, true};
    return g;
}

void check_list(const std::vector<rp::Grant>& list, const std::set<std::uint16_t>& known, const std::string& who) {
    std::set<std::uint16_t> seen;
    int last = 0;
    for (const rp::Grant& grant : list) {
        require(known.count(grant.id), who + " learns " + std::to_string(grant.id) + ", which is not in the draw");
        require(seen.insert(grant.id).second, who + " learns " + std::to_string(grant.id) + " twice");
        require(grant.level >= last && grant.level >= 1 && grant.level <= rp::kLastLevelMax,
                who + " learns " + std::to_string(grant.id) + " at level " + std::to_string(grant.level));
        last = grant.level;
    }
}

std::size_t longest = 0;

// The game's list of one hero, as the rebuild writes it into the record.
void check_record(const rp::Game& g, gba::GbaBus& b, const rp::Plan& plan, unsigned hero, unsigned cls, int level) {
    const std::uint32_t record = g.records + hero * g.record_size;
    const std::string who = "hero " + std::to_string(hero) + " in class " + std::to_string(cls) + " at level " + std::to_string(level);
    std::vector<rp::Grant> all = plan.grants[hero];
    if (plan.by_class) all.insert(all.end(), plan.classes[cls].begin(), plan.classes[cls].end());
    std::set<std::uint16_t> learned;
    for (const rp::Grant& grant : all)
        if (grant.level <= level) learned.insert(grant.id);
    // Six the story teaches, not among the learned, and two worn items' Psynergy.
    std::vector<std::uint16_t> story, worn;
    for (std::uint16_t id = 140; story.size() < 6; ++id)
        if (!learned.count(id)) story.push_back(id);
    for (unsigned i = 0; i < rp::kSlots; ++i) b.write16(record + rp::kAbilities + i * 4u, i < 6 ? story[i] : 0);
    for (unsigned i = 0; i < rp::kItemSlots; ++i) b.write16(record + rp::kItems + i * 2u, 0);
    for (std::uint16_t item = 1; item < 0x100 && worn.size() < 2; ++item) {
        const std::uint32_t row = g.item_table + item * rp::kItemSize;
        const std::uint16_t ability = b.read16(row + rp::kItemAbility);
        if (b.read8(row + rp::kItemKind) != rp::kItemGrantsAbility || std::count(story.begin(), story.end(), ability)) continue;
        b.write16(record + rp::kItems + static_cast<std::uint32_t>(worn.size()) * 2u, item | rp::kEquipped);
        worn.push_back(ability);
    }
    b.write8(record + rp::kLevel, static_cast<std::uint8_t>(level));
    b.write8(record + rp::kClass, static_cast<std::uint8_t>(cls));
    if (!rp::rebuild(g, b, hero)) return require(false, who + ": the game's own list is used");
    std::set<std::uint16_t> now;
    unsigned filled = 0;
    for (unsigned i = 0; i < rp::kSlots; ++i)
        if (const std::uint16_t w = b.read16(record + rp::kAbilities + i * 4u)) {
            require(now.insert(w & rp::kIdMask).second, who + " has " + std::to_string(w & rp::kIdMask) + " twice");
            ++filled;
        }
    for (const std::uint16_t id : story) require(now.count(id), who + " lost what the story taught");
    for (const std::uint16_t id : worn) require(now.count(id), who + " lost what an item teaches");
    for (const rp::Grant& grant : plan.grants[hero])
        require(grant.level > level || now.count(grant.id), who + " lost their own " + std::to_string(grant.id));
    longest = std::max(longest, learned.size());
    int first_kept = 99, last_lost = 0;
    if (plan.by_class)
        for (const rp::Grant& grant : plan.classes[cls]) {
            if (grant.level > level) continue;
            if (!now.count(grant.id)) last_lost = std::max(last_lost, grant.level);
            else if (std::none_of(plan.grants[hero].begin(), plan.grants[hero].end(), [&](auto own) { return own.id == grant.id; }) &&
                     !std::count(worn.begin(), worn.end(), grant.id))
                first_kept = std::min(first_kept, grant.level);
        }
    require(last_lost == 0 || filled == rp::kSlots, who + " does not know all they learned, with room left");
    require(last_lost <= first_kept, who + " lost what was learned at level " + std::to_string(last_lost) + " and kept level " + std::to_string(first_kept));
}

// Every Psynergy that some room asks for (PSYNERGY_ON_ACTOR and its like in the
// decompiled games): Growth, Frost, Douse, Whirlwind, Ply, and from 133 on
// those that are only for the field.
constexpr std::uint16_t kPuzzlesBrokenSeal[] = {12, 24, 33, 78, 93, 140, 141, 142, 143, 144, 145, 146, 147, 148, 149};
constexpr std::uint16_t kPuzzlesLostAge[] = {12, 24, 33, 78, 133, 134, 135, 136, 137, 138, 139, 140, 141, 142, 143, 144, 145, 147, 148, 151, 152, 153, 154, 156};

void check_puzzles(const rp::Game& g, std::span<const std::uint16_t> puzzles) {
    std::set<std::uint16_t> keys, taught;
    for (int k = 0; k < g.key_count; ++k) keys.insert(g.keys[k].id);
    for (int c = 0; c < g.classes.count; ++c)
        for (const rp::Grant& grant : rp::learn_list(g, rp::class_record(rp::class_records(g), c))) taught.insert(grant.id);
    for (const std::uint16_t id : puzzles)
        require(keys.count(id) || !taught.count(id), "puzzle Psynergy " + std::to_string(id) + " comes from a class, and nobody is sure to learn it");
}

void check_psynergy(const rp::Game& g, gba::GbaBus& b, unsigned bits, const gsr::challenge::Config& solo) {
    const bool fair = bits & 1u, skills = bits & 2u, by_class = bits & 4u;
    const rp::Plan plan = rp::make_plan(g, seed_now, solo, fair, skills, by_class);
    std::set<std::uint16_t> known;
    for (const rp::Spell& s : rp::draw_pool(g, skills)) known.insert(s.id);
    for (int k = 0; k < g.key_count; ++k) known.insert(g.keys[k].id);
    const auto there = [&](unsigned hero) {
        return solo.size == 0 || std::count(solo.picks.begin(), solo.picks.begin() + solo.size, hero);
    };
    for (int k = 0; k < g.key_count; ++k) {
        bool held = false;
        for (unsigned hero = 0; hero < static_cast<unsigned>(g.heroes); ++hero)
            for (const rp::Grant& grant : plan.grants[hero])
                held |= there(hero) && grant.id == g.keys[k].id && grant.level <= (solo.size ? 1 : g.join_level[hero]);
        require(held, "nobody knows puzzle Psynergy " + std::to_string(g.keys[k].id) + " when they join");
    }
    if (fair) {
        bool heals = false;
        for (unsigned hero = 0; hero < static_cast<unsigned>(g.heroes); ++hero)
            for (const rp::Grant& grant : plan.grants[hero])
                heals |= (solo.size ? there(hero) : (g.starters >> hero & 1u) != 0) && (grant.id == 90 || grant.id == 93) &&
                         grant.level <= rp::pool_level(g, grant.id);
        require(heals, "Fair Play, and nobody heals from the start");
    }
    rp::Config run;
    run.seed = seed_now, run.psynergy = true, run.fair_psynergy = fair, run.enemy_skills = skills, run.by_class = by_class;
    rp::store(g, run);
    gsr::challenge::store(solo);
    for (unsigned hero = 0; hero < static_cast<unsigned>(g.heroes); ++hero) {
        check_list(plan.grants[hero], known, "hero " + std::to_string(hero));
        for (const int level : {1, g.join_level[hero], 25, 50, 99})
            for (std::size_t c = 1; c < (by_class ? plan.classes.size() : 2u); ++c)
                if (!by_class || !plan.classes[c].empty()) check_record(g, b, plan, hero, static_cast<unsigned>(c), level);
    }
    for (std::size_t c = 0; by_class && c < plan.classes.size(); ++c) {
        check_list(plan.classes[c], known, "class " + std::to_string(c));
        const std::uint8_t* own = rp::class_record(rp::class_records(g), static_cast<int>(c));
        std::set<std::uint16_t> usual;
        for (const rp::Grant& grant : rp::learn_list(g, own)) usual.insert(grant.id);
        if (rp::class_type(own)) require(usual.empty() == plan.classes[c].empty(), "class " + std::to_string(c) + " learns nothing");
    }
    const rp::Plan again = rp::make_plan(g, seed_now, solo, fair, skills, by_class);
    const auto same = [](const std::vector<rp::Grant>& a, const std::vector<rp::Grant>& b) {
        return std::equal(a.begin(), a.end(), b.begin(), b.end(), [](auto x, auto y) { return x.level == y.level && x.id == y.id; });
    };
    require(std::equal(plan.grants.begin(), plan.grants.end(), again.grants.begin(), same) &&
                std::equal(plan.classes.begin(), plan.classes.end(), again.classes.begin(), again.classes.end(), same),
            "the same seed gives other Psynergy");
}

// Challenge Mode alone: the leader knows every puzzle Psynergy, in any class.
void check_leader(const rp::Game& g, gba::GbaBus& b, const gsr::challenge::Config& party) {
    rp::store(g, {});
    gsr::challenge::store(party);
    const unsigned hero = party.picks[0];
    const std::uint32_t record = g.records + hero * g.record_size;
    for (int cls = 1; cls < g.classes.count; ++cls) {
        if (!rp::class_type(rp::class_record(rp::class_records(g), cls))) continue;
        for (unsigned i = 0; i < rp::kSlots; ++i) b.write32(record + rp::kAbilities + i * 4u, 0);
        for (unsigned i = 0; i < rp::kItemSlots; ++i) b.write16(record + rp::kItems + i * 2u, 0);
        b.write8(record + rp::kLevel, 1);
        b.write8(record + rp::kClass, static_cast<std::uint8_t>(cls));
        const std::string who = "the leader, hero " + std::to_string(hero) + " in class " + std::to_string(cls);
        if (!rp::rebuild(g, b, hero)) return require(false, who + ": the game's own list is used");
        std::set<std::uint16_t> now;
        for (unsigned i = 0; i < rp::kSlots; ++i) now.insert(b.read16(record + rp::kAbilities + i * 4u) & rp::kIdMask);
        for (int k = 0; k < g.key_count; ++k)
            require(now.count(g.keys[k].id), who + " does not know puzzle Psynergy " + std::to_string(g.keys[k].id));
    }
}

// All places visited in a random order; `owned` Djinn are there before.
void check_djinn(const rd::Game& g, gba::GbaBus& b, rp::Rng& pick, int owned) {
    const std::vector<int> target = rd::plan(g, seed_now);
    std::vector<int> sorted = target;
    std::sort(sorted.begin(), sorted.end());
    for (int i = 0; i < g.count; ++i) require(sorted[static_cast<std::size_t>(i)] == i, "the places do not give each Djinni once");
    require(target == rd::plan(g, seed_now), "the same seed gives other Djinn");
    for (int h = 0; h < g.heroes; ++h)
        for (std::uint32_t e = 0; e < 4; ++e) b.write32(g.records + h * g.record_size + rd::kOwned + e * 4u, 0);
    const auto take = [&](rd::Djinni d) {
        const std::uint32_t at = g.records + pick.below(static_cast<unsigned>(g.heroes)) * g.record_size + rd::kOwned + d.element * 4u;
        b.write32(at, b.read32(at) | 1u << d.index);
    };
    std::vector<int> places;
    for (int i = 0; i < g.count; ++i) places.push_back(i);
    for (std::size_t i = places.size() - 1; i > 0; --i) std::swap(places[i], places[pick.below(static_cast<unsigned>(i + 1))]);
    // A place already emptied before the shuffle came gave its own.
    for (int i = 0; i < owned; ++i) take(g.djinn[places[static_cast<std::size_t>(i)]]);
    for (std::size_t i = static_cast<std::size_t>(owned); i < places.size(); ++i) {
        const rd::Djinni given = rd::given_for(g, b, seed_now, g.djinn[places[i]]);
        require(rd::index_of(g, given) >= 0, "a place gives a Djinni of the other game");
        require(!rd::owned(g, b, given), "place " + std::to_string(places[i]) + " gives a Djinni that is owned already");
        take(given);
    }
    for (int i = 0; i < g.count; ++i) require(rd::owned(g, b, g.djinn[i]), "a Djinni is found nowhere");
}

// The numbers an enemy fights with and pays: +0xF..+0x1D, and coins and
// experience behind its abilities and weaknesses.
std::vector<std::uint8_t> numbers(const rd::Game& g, const std::uint8_t* record) {
    const std::uint32_t rewards = g.run->enemies.abilities + 20u;
    std::vector<std::uint8_t> out(record + 0xF, record + 0x1E);
    for (const std::uint32_t at : {0u, 1u, 6u, 7u}) out.push_back(record[rewards + at]);
    return out;
}

// Every place under this seed, fought as the game does it: the pending
// halfword, fight(n), then a frame. `rom`: as the file has it.
std::set<unsigned> fights_seen;
void check_fights(const rd::Game& g, gba::GbaBus& b, const std::vector<std::uint8_t>& rom) {
    for (int h = 0; h < g.heroes; ++h)
        for (std::uint32_t e = 0; e < 4; ++e) b.write32(g.records + h * g.record_size + rd::kOwned + e * 4u, 0);
    rp::Config config;
    config.seed = seed_now, config.djinn = true;
    const auto run = rp::encode(config);
    for (unsigned i = 0; i < 8; ++i) b.write8(g.run->config + i, run[i]);
    const auto same_rom = [&] { return std::equal(rom.begin(), rom.end(), b.rom_ptr()); };
    for (int i = 0; i < g.count; ++i) {
        const rd::Djinni spot = g.djinn[i], given = rd::given_for(g, b, seed_now, spot);
        const unsigned n = spot.element * 20u + spot.index;
        const std::string where = "the fight at place " + std::to_string(n);
        const std::size_t own = rd::fight_record(g, b, n);
        require(own != 0, where + " is not found in the ROM");
        if (!own) continue;
        b.write16(g.pending, static_cast<std::uint16_t>((300u + n) | (i % 2 ? 0x800u : 0u)));
        std::uint32_t r[16] = {n};
        r[14] = g.fight_ret | 1u;
        rd::on_entry(g, g.fight_pc, r);
        rd::frame(g);
        require(r[0] / 20u == given.element && rd::index_of(g, {given.element, static_cast<std::uint8_t>(r[0] % 20u)}) >= 0,
                where + " is with number " + std::to_string(r[0]) + ", not one of the given element");
        const std::size_t enemy = rd::fight_record(g, b, r[0]);
        require(enemy && numbers(g, b.rom_ptr() + enemy) == numbers(g, rom.data() + own),
                where + " is with another strength: level " + std::to_string(enemy ? b.rom_ptr()[enemy + 0xF] : 0) + ", not " + std::to_string(rom[own + 0xF]));
        // The rest of the enemy, its spells for one, stays its own.
        require(enemy && std::equal(rom.data() + enemy + 0x1E, rom.data() + enemy + g.run->enemies.abilities + 20u, b.rom_ptr() + enemy + 0x1E),
                where + ": the enemy has other spells");
        fights_seen.insert(n * 4u + given.element);
        if (i % 3 == 0) continue;                           // the next fight without a frame between them
        b.write16(g.pending, 0);
        rd::frame(g);
        require(same_rom(), where + " leaves the ROM changed");
    }
    b.write16(g.pending, 0);
    for (unsigned i = 0; i < 8; ++i) b.write8(g.run->config + i, 0);
    rd::frame(g);
    require(same_rom(), "the last fight leaves the ROM changed");
}

// The skills of enemies that Random Psynergy draws are read once, by the
// lowest level of who has them. A savestate from the middle of a fight can
// make that moment one where an enemy has another's level. Call it first.
void check_skills_in_a_fight(const rd::Game& g, gba::GbaBus& b, const std::vector<std::uint8_t>& rom) {
    const auto& e = g.run->enemies;
    const auto lowest = [&](const std::uint8_t* image, unsigned skill) {
        int level = 100;
        for (int i = 0; i < e.count; ++i) {
            const std::uint8_t* record = image + (e.address - 0x08000000u) + std::size_t{e.stride} * static_cast<std::size_t>(i);
            for (std::uint32_t k = 0; record[0xF] && k < 8; ++k)
                if ((record[e.abilities + 2 * k] | record[e.abilities + 2 * k + 1] << 8) == static_cast<int>(skill))
                    level = std::min<int>(level, record[0xF]);
        }
        return level;
    };
    const auto taught = [&](unsigned skill) {
        const auto& spells = rp::pool(*g.run).spells;
        return std::any_of(spells.begin(), spells.end(), [&](const rp::Spell& s) { return s.id == skill; });
    };
    rp::Config config;
    config.djinn = true;
    bool telling = false;                                   // a fight that does move a skill's lowest level
    for (config.seed = 1; config.seed < 200 && !telling; ++config.seed) {
        const auto run = rp::encode(config);
        for (unsigned i = 0; i < 8; ++i) b.write8(g.run->config + i, run[i]);
        for (int i = 0; i < g.count && !telling; ++i) {
            b.write16(g.pending, static_cast<std::uint16_t>(300u + g.djinn[i].element * 20u + g.djinn[i].index));
            rd::frame(g);
            // Not by enemy_skills: asking it here would already read them. The kinds are those a hero can use
            // and no class teaches.
            const std::uint8_t* rows = rom.data() + (g.run->abilities.address - 0x08000000u);
            for (unsigned id = 3; id < static_cast<unsigned>(g.run->abilities.count) && !telling; ++id)
                telling = rp::hero_kind(rows[std::size_t{g.run->abilities.size} * id + 1]) && !taught(id) && lowest(rom.data(), id) < 100 &&
                          lowest(b.rom_ptr(), id) != lowest(rom.data(), id);
        }
    }
    require(telling, "no fight moves a skill's lowest level");
    for (const auto& s : rp::enemy_skills(*g.run))
        require(s.level == std::clamp(lowest(rom.data(), s.id), 1, rp::pool(*g.run).top_level),
                "skill " + std::to_string(s.id) + " has level " + std::to_string(s.level) + " after a fight was on when it was read");
    b.write16(g.pending, 0);
    for (unsigned i = 0; i < 8; ++i) b.write8(g.run->config + i, 0);
    rd::frame(g);
}

}  // namespace

int main(int argc, char** argv) {
    if (argc < 3) return std::fprintf(stderr, "mode_plans_test tbs|tla ROM [SEEDS]\n"), 2;
    const bool tla = std::string(argv[1]) == "tla";
    const unsigned seeds = argc > 3 ? static_cast<unsigned>(std::atoi(argv[3])) : 400u;
    std::ifstream file(argv[2], std::ios::binary);
    const std::vector<std::uint8_t> rom{std::istreambuf_iterator<char>(file), {}};
    if (rom.size() < 0x100000u) return std::fprintf(stderr, "cannot read %s\n", argv[2]), 2;
    static gba::GbaBus bus;
    std::vector<std::uint8_t> image = rom;                  // the running game's: a fight changes it, `rom` stays as the file is
    bus.set_rom(image.data(), image.size());
    gbarecomp::set_active_bus(&bus);
    const rp::Game& psynergy = tla ? lost_age() : rp::tbs::game();
    const rd::Game& djinn = tla ? lost_age_djinn() : rd::tbs::game();
    static gsr::challenge::Game rules{};
    rules.config = 0x02000028u, rules.heroes = psynergy.heroes;
    gsr::challenge::install(rules);
    if (rp::pool(psynergy).spells.size() != (tla ? 154u : 74u))
        return std::fprintf(stderr, "the class table is not where the USA/Europe ROM has it\n"), 2;
    check_skills_in_a_fight(djinn, bus, rom);
    check_puzzles(psynergy, tla ? std::span<const std::uint16_t>(kPuzzlesLostAge) : kPuzzlesBrokenSeal);
    rp::Rng pick(20261228u, 98, 0);
    for (unsigned n = 0; n < seeds && failures <= 10; ++n) {
        seed_now = 1u + static_cast<unsigned>(pick.below(0x01FFFFFFu));
        for (choice_now = 0; choice_now < 8; ++choice_now) {
            check_psynergy(psynergy, bus, choice_now, {});
            gsr::challenge::Config party;
            party.size = static_cast<std::uint8_t>(1 + pick.below(3));
            for (unsigned i = 0; i < party.size;) {
                const auto hero = static_cast<std::uint8_t>(pick.below(static_cast<unsigned>(psynergy.heroes)));
                if (std::count(party.picks.begin(), party.picks.begin() + i, hero) == 0) party.picks[i++] = hero;
            }
            check_psynergy(psynergy, bus, choice_now, party);
            if (n < 8) check_leader(psynergy, bus, party);
        }
        check_djinn(djinn, bus, pick, 0);
        check_djinn(djinn, bus, pick, static_cast<int>(pick.below(static_cast<unsigned>(djinn.count))));
    }
    // Each place with each element: a few hundred seeds more, only for this.
    for (unsigned n = 0; n < 400 && failures <= 10 && fights_seen.size() < static_cast<std::size_t>(djinn.count) * 4u; ++n) {
        seed_now = 1u + static_cast<unsigned>(pick.below(0x01FFFFFFu));
        check_fights(djinn, bus, rom);
    }
    require(fights_seen.size() == static_cast<std::size_t>(djinn.count) * 4u, "not every place was fought with every element");
    if (failures) return 1;
    std::printf("%u seeds: every puzzle can be solved and every Djinni found; at most %zu spells learned.\n", seeds, longest);
}
