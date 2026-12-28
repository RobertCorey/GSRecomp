// Random Items, Coins, Weapons and Armor over many seeds, with the games' own
// item and shop tables: whatever the seed, a run can be finished and nothing
// is handed out that the games cannot hold. Reads the player's ROM files:
//   mode_seeds_test tbs|tla ROM [SEEDS]
//   mode_seeds_test tbs|tla ROM show RUN      what a run (its 16 hex digits in a save) puts where, for seeds.py
// The rules:
//   1. Items the story or a Psynergy needs stay where they were, once each. So
//      nothing can end up behind itself or out of reach: the way through the
//      game is the usual one. Which items those are is not taken from the
//      planner but from the games' own room code (`needed` below).
//   2. Every place gives a real item, or 1 to 999,999 coins; people never
//      hand out coins (their script can only give an item).
//   3. What is not ticked stays as it was.
//   4. Each weapon and piece of armor has one home, when they are ticked.
//   5. Every other item is found as often as before.
//      Rules 4 and 5 count what the draw put on The Lost Age's eight Mimics,
//      and that is found nowhere: a run lacks up to eight finds, never one of
//      rule 1. Leaving the Mimics out of the draw would change the runs
//      already begun; it needs a new version of the save bytes.
//   6. No shop loses all its goods; none sells a story or Psynergy item it
//      did not sell before.
//   7. A Mimic keeps its fight.
//   8. The same seed gives the same run.
// Runs begun before the pooled planner (versions up to 5 of the save bytes)
// deal everything with Items and mix coins in: for them 3 to 5 do not hold.
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <map>
#include <span>
#include <string>
#include <vector>

#include "../../../The Lost Age/src/tla_treasure_randomizer_data.h"
#include "../../../The Lost Age/src/tla_treasure_regions.h"
#include "../../src/treasure_randomizer_data.h"
#include "treasure_randomizer.h"

namespace tr = gsr::treasure;
using gsr::random_psynergy::Config;

namespace {

struct Rom {
    std::vector<std::uint8_t> bytes;
    std::uint8_t read8(std::uint32_t a) const { return bytes.at(a - 0x08000000u); }
    std::uint16_t read16(std::uint32_t a) const { return static_cast<std::uint16_t>(read8(a) | read8(a + 1) << 8); }
};

int failures = 0;
unsigned seed_now = 0, choice_now = 0;
void require(bool condition, const std::string& message) {
    if (condition) return;
    if (++failures <= 10)
        std::fprintf(stderr, "FAILED: seed %u, choices %03X: %s\n", seed_now, choice_now, message.c_str());
}

// Every item that the rooms and the story ask for: used on somebody or
// something, looked for in the bags, or taken away. Collected from all such
// calls and tables of the decompiled games (USE_ITEM, PartyInventory_FindMember,
// _Remove, _Discard, ...). Then the items that teach a Psynergy of the puzzles.
// Left out: Lucky Medals and Game Tickets, which only the games of luck take.
constexpr std::uint16_t kNeededBrokenSeal[] = {65, 184, 185, 220, 221, 223, 224, 225, 230, 231, 232, 234, 235, 237, 242, 243, 244,
                                               200, 201, 202, 203, 204, 205, 206, 207};
constexpr std::uint16_t kNeededLostAge[] = {65, 222, 223, 224, 242, 243, 244, 245, 326, 439, 440, 441, 448, 449, 451, 452, 453, 454, 455, 456, 457, 458, 459, 460,
                                            198, 199, 200, 201, 202, 203, 204, 205, 206, 207, 208, 209, 210, 213, 214, 215, 217};
std::span<const std::uint16_t> needed;
bool is_needed(std::uint32_t id) { return std::find(needed.begin(), needed.end(), id) != needed.end(); }

constexpr std::uint8_t kNeverDropped = 8;  // item flags: a story or Psynergy item

Config choices(std::uint32_t seed, unsigned bits, bool pooled, bool regional) {
    Config c;
    c.seed = seed;
    c.treasure = bits & 1u, c.coins = bits & 2u, c.weapon_finds = bits & 4u, c.armour_finds = bits & 8u;
    c.fair_items = bits & 16u, c.fair_coins = bits & 32u, c.fair_shops = bits & 64u, c.bargains = bits & 128u;
    c.pooled_loot = pooled, c.regional_artifacts = pooled && regional;
    return c;
}

std::vector<std::uint16_t> stock(const std::uint8_t* shops, unsigned id, std::size_t from, std::size_t to) {
    std::vector<std::uint16_t> out;
    for (std::size_t at = from; at < to; at += 2)
        if (const auto v = shops[id * tr::kShopSize + at] | shops[id * tr::kShopSize + at + 1] << 8)
            out.push_back(static_cast<std::uint16_t>(v));
    return out;
}

void check(tr::Randomizer& r, const Rom& pristine, Rom& rom, std::uint32_t items_at, std::uint32_t shops_at, const Config& c) {
    r.apply(rom.bytes.data(), items_at, shops_at, c);
    const auto& items = r.items;
    const tr::ShopItemOrder order{items};
    const auto gear = [&](std::uint32_t id) { return order.group(static_cast<std::uint16_t>(id)); };  // weapon, armor, item (rings too)
    const auto kept = [&](std::uint32_t id) { return items[id].type == tr::kPsynergyItem || (items[id].flags & kNeverDropped); };
    const bool enabled[3] = {c.weapon_finds, c.armour_finds, c.treasure};
    std::map<std::uint32_t, int> homes, before, after;
    int coins_before = 0, coins_after = 0;
    for (std::size_t i = 0; i < r.tables.spots.size(); ++i) {
        const tr::Spot& spot = r.tables.spots[i];
        const tr::Content& now = r.plan.contents[i];
        const tr::Content old{spot.coins, spot.value};
        const std::string where = std::string(spot.place) + " " + std::to_string(spot.key);
        if (now.coins) {
            require(now.value >= 1 && now.value <= tr::kCoinCap, where + " gives " + std::to_string(now.value) + " coins");
            require(spot.kind == tr::SpotKind::Field, where + ": a person hands out coins");
            ++coins_after;
        } else {
            require(now.value > 0 && now.value < items.size() && items[now.value].type <= 10, where + " gives no real item");
            if (now.value >= items.size()) return;
            if (gear(now.value) < 2) ++homes[now.value];
            else ++after[now.value];
        }
        if (old.coins) ++coins_before;
        else if (gear(old.value) == 2) ++before[old.value];
        if (!old.coins && is_needed(old.value)) require(now == old, where + " no longer gives item " + std::to_string(old.value) + ", which the story needs");
        if (!now.coins && is_needed(now.value)) require(now == old, where + " gives item " + std::to_string(now.value) + ", which belongs elsewhere");
        if (r.tables.mimic(spot)) require(now.coins || (!kept(now.value) && !is_needed(now.value)), where + " is a Mimic, and item " + std::to_string(now.value) + " is lost on it");
        const bool off = c.pooled_loot && (old.coins ? !c.coins : !enabled[gear(old.value)]);
        if (spot.fixed || off || (!old.coins && kept(old.value)))
            require(now == old, where + " changed, though it should stay");
    }
    for (const auto& [id, n] : before)
        if (c.pooled_loot) require(after[id] >= n, "item " + std::to_string(id) + " is found " + std::to_string(after[id]) + " times instead of " + std::to_string(n));
    if (c.pooled_loot && !c.weapon_finds && !c.armour_finds) require(coins_before == coins_after, "the number of places with coins changed");

    std::map<std::uint32_t, int> sold;
    const std::uint8_t *old_shops = &pristine.bytes[shops_at - 0x08000000u], *new_shops = &rom.bytes[shops_at - 0x08000000u];
    for (unsigned id = 1; id < r.tables.shops; ++id) {
        const auto was = stock(old_shops, id, 0, tr::kShopStock * 2), now = stock(new_shops, id, 0, tr::kShopStock * 2);
        const auto rare = stock(new_shops, id, tr::kShopStock * 2, tr::kShopKindAt), was_rare = stock(old_shops, id, tr::kShopStock * 2, tr::kShopKindAt);
        const std::string shop = "shop " + std::to_string(id);
        require(was.empty() == now.empty(), shop + (was.empty() ? " got goods" : " sells nothing"));
        if (!c.treasure) require(was == now && rare == was_rare, shop + " changed, though Items is off");
        for (const auto* list : {&now, &rare})
            for (const auto item : *list) {
                require(item < items.size() && items[item].type <= 10, shop + " sells what is no item");
                if (item >= items.size()) return;
                if (gear(item) < 2) ++sold[item];
                const bool sold_before = std::count(was.begin(), was.end(), item) || std::count(was_rare.begin(), was_rare.end(), item);
                require(!(kept(item) || is_needed(item)) || sold_before, shop + " sells story item " + std::to_string(item));
            }
        for (const auto item : was)
            if (kept(item) || is_needed(item)) require(std::count(now.begin(), now.end(), item) > 0, shop + " no longer sells item " + std::to_string(item));
        for (const auto item : was_rare) require(std::count(rare.begin(), rare.end(), item) > 0, shop + " lost an artifact");
    }
    if (c.pooled_loot && c.treasure)
        for (const auto& [id, n] : sold)
            if (enabled[gear(id)] && !kept(id)) require(n == 1, "weapon or armor " + std::to_string(id) + " is in " + std::to_string(n) + " shops");
    for (const auto& [id, n] : homes)
        if (c.pooled_loot && enabled[gear(id)])
            require(n == 1 && (sold[id] == 0), "weapon or armor " + std::to_string(id) + " is in " + std::to_string(n) +
                                                   " places and " + std::to_string(sold[id]) + " shops");
    for (std::size_t i = 0; i < items.size(); ++i) {
        const int price = rom.read16(items_at + static_cast<std::uint32_t>(i) * 0x2Cu);
        if (c.treasure && c.bargains) require(items[i].price == 0 ? price == 0 : price >= 5 && price <= 1000, "a bargain costs " + std::to_string(price));
        else require(price == items[i].price, "a price changed without Bargains");
    }
}

// The Lost Age's Mimics, by its treasure table: rows of kind, hint, flag and the number of the fight, which no plan may write over.
std::vector<std::uint16_t> mimics_of(const Rom& rom) {
    std::vector<std::uint16_t> out;
    std::uint32_t at = 0x080F2204u;
    while (rom.read16(at)) {
        for (at += 4; rom.read16(at) && !(rom.read16(at) & 0x4000u); at += 8)
            if (rom.read16(at) == 0x81u) out.push_back(rom.read16(at + 4) & 0xFFFu);
    }
    return out;
}

// What a run puts where, a line each: "field FLAG coins|item VALUE", "gift SCENE ITEM GIVEN", "shop ID ITEM...", "artifact ID ITEM...", "price ITEM COINS".
int show(tr::Randomizer& r, Rom& rom, std::uint32_t items_at, std::uint32_t shops_at, const std::string& hex) {
    std::uint8_t raw[8];
    if (hex.size() != 16) return 2;
    for (std::size_t i = 0; i < 8; ++i) raw[i] = static_cast<std::uint8_t>(std::stoul(hex.substr(2 * i, 2), nullptr, 16));
    const Config c = gsr::random_psynergy::decode(raw);
    if (!c.seed) return std::fprintf(stderr, "%s is no run\n", hex.c_str()), 2;
    r.apply(rom.bytes.data(), items_at, shops_at, c);
    for (std::size_t i = 0; i < r.tables.spots.size(); ++i) {
        const tr::Spot& spot = r.tables.spots[i];
        if (spot.kind == tr::SpotKind::Field && !r.field.contains(spot.key)) continue;
        const tr::Content to = r.plan.contents.empty() ? tr::Content{spot.coins, spot.value} : r.plan.contents[i];
        if (spot.kind == tr::SpotKind::Field) std::printf("field %u %s %u\n", unsigned{spot.key}, to.coins ? "coins" : "item", unsigned(to.value));
        else std::printf("gift %u %u %u\n", unsigned{spot.key}, unsigned(spot.value), unsigned(to.value));
    }
    const std::uint8_t* shops = &rom.bytes[shops_at - 0x08000000u];
    for (unsigned id = 1; id < r.tables.shops; ++id)
        for (const bool rare : {false, true}) {
            std::printf(rare ? "artifact %u" : "shop %u", id);
            for (const auto item : rare ? stock(shops, id, tr::kShopStock * 2, tr::kShopKindAt) : stock(shops, id, 0, tr::kShopStock * 2)) std::printf(" %u", unsigned{item});
            std::printf("\n");
        }
    for (std::size_t i = 0; i < r.items.size(); ++i) std::printf("price %zu %u\n", i, unsigned{rom.read16(items_at + static_cast<std::uint32_t>(i) * 0x2Cu)});
    return 0;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc < 3) return std::fprintf(stderr, "mode_seeds_test tbs|tla ROM [SEEDS]\n"), 2;
    const bool lost_age = std::string(argv[1]) == "tla";
    const unsigned seeds = argc > 3 ? static_cast<unsigned>(std::atoi(argv[3])) : 400u;
    std::ifstream file(argv[2], std::ios::binary);
    const Rom pristine{{std::istreambuf_iterator<char>(file), {}}};
    if (pristine.bytes.size() < 0x100000u) return std::fprintf(stderr, "cannot read %s\n", argv[2]), 2;
    // The USA/Europe ROMs' tables, as in treasure_randomizer_tbs.h and tla_treasure_randomizer.h.
    const std::uint32_t items_at = lost_age ? 0x080B2364u : 0x0807B6A8u, shops_at = lost_age ? 0x0810C3F4u : 0x080B41ACu;
    const tr::GameTables tables = lost_age
        ? tr::GameTables{tr::tla_data::spots, {tr::tla_data::shop_items, tr::tla_data::shop_weapons, tr::tla_data::shop_armour}, 461, 32, tr::tla_data::region_sections, tr::tla_data::mimics}
        : tr::GameTables{tr::tbs_data::spots, {tr::tbs_data::shop_items, tr::tbs_data::shop_weapons, tr::tbs_data::shop_armour}, 269, 35};
    needed = lost_age ? std::span<const std::uint16_t>(kNeededLostAge) : kNeededBrokenSeal;
    tr::Randomizer r{tables};
    Rom rom = pristine;
    r.capture(pristine, items_at, shops_at);
    if (r.items[1].type != 1) return std::fprintf(stderr, "the item table is not where the USA/Europe ROM has it\n"), 2;
    if (argc > 4) return show(r, rom, items_at, shops_at, argv[4]);
    const std::vector<std::uint16_t> mimics = lost_age ? mimics_of(pristine) : std::vector<std::uint16_t>{};
    if (lost_age && mimics.size() != 9) return std::fprintf(stderr, "the treasure table is not where the USA/Europe ROM has it\n"), 2;
    unsigned runs = 0;
    gsr::treasure::Rng pick(20261226u, 99);
    for (unsigned n = 0; n < seeds; ++n) {
        seed_now = 1u + static_cast<unsigned>(pick.below(0x01FFFFFFu));
        // Every mix of the four ticks, with some mix of the other choices.
        for (unsigned bits = 1; bits < 16; ++bits, ++runs) {
            choice_now = bits | static_cast<unsigned>(pick.below(16)) << 4;
            const Config c = choices(seed_now, choice_now, n % 8 > 1, n % 8 != 2);
            check(r, pristine, rom, items_at, shops_at, c);
            for (const auto flag : mimics) require(!r.field.contains(flag), "treasure " + std::to_string(flag) + " is written over the number of a Mimic's fight");
            if (bits == 15) {
                const auto first = r.plan.contents;
                const auto shops = r.shops;
                r.apply(rom.bytes.data(), items_at, shops_at, Config{});
                require(rom.bytes == pristine.bytes, "loading a file without a run leaves the shops or prices changed");
                r.apply(rom.bytes.data(), items_at, shops_at, c);
                require(first == r.plan.contents && shops == r.shops, "the same seed gives another run");
            }
        }
        if (failures > 10) break;
    }
    if (failures) return 1;
    std::printf("%u runs of %u seeds keep every rule.\n", runs, seeds);
}
