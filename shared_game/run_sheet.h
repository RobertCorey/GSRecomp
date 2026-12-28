// F1 > Game shows the run code. Press Show to reveal Psynergy by hero
// and level, plus the randomized equipment.
//
// The sheet is written on the emulation thread whenever the loaded file's
// run changes (the plans read the bus and the ROM image) and read by the F1
// window under a lock. The Show choice is not saved: every launch starts
// hidden, so nothing is seen by accident.
#pragma once
#include <algorithm>
#include <cstdint>
#include <functional>
#include <map>
#include <mutex>
#include <span>
#include <string>
#include <vector>

#include "challenge_mode.h"
#include "companion_bridge.h"
#include "game_report.h"
#include "gs_text_encode.h"
#include "random_djinn.h"
#include "random_psynergy.h"
#include "random_weapons.h"
#include "run_code.h"
#include "host_config_ui.h"
#ifdef GBARECOMP_HAVE_IMGUI
#include "imgui.h"
#endif

namespace gsr::run_sheet {

struct Section {
    std::string title;
    std::vector<std::string> lines;
    std::vector<random_psynergy::Grant> grants = {};  // a Psynergy section's rows by number, for a test
};

using ItemName = std::function<std::string(std::uint16_t)>;

struct Game {
    const random_psynergy::Game* psynergy;
    const random_weapons::Game* equipment;  // its text tables serve every name
    std::span<const char* const> hero_names;  // when a record has no name yet
    // A game's Random Treasure lines (none: the game has no Random Treasure).
    void (*treasure)(const random_psynergy::Config&, std::vector<Section>&, const ItemName&) = nullptr;
    std::uint32_t class_name_text = 0;  // class names: text line base + class index
    const random_djinn::Game* djinn = nullptr;  // Random Djinn (none: not in this game)
    std::uint32_t djinn_name_text = 0;  // Djinni names: base + element * 20 + index
    // Classes of this type are the story's own, of somebody outside the run
    // (The Broken Seal: Jenna in the prologue), who learns nothing By class.
    std::uint32_t story_class_type = 0;
    // The items that give the classes of types 15 to 17 (0: not in this game).
    std::uint16_t class_items[3] = {};
};

// The run a file's bytes describe: one seed (both blocks hold the same one)
// and the choices. 0 seed: not a randomizer run.
inline run_code::Run run_of(const random_psynergy::Config& p, const random_weapons::Config& e) {
    namespace rc = run_code;
    rc::Run r;
    r.seed = p.seed ? p.seed : e.seed;
    r.pooled_loot = p.pooled_loot;
    r.regional_artifacts = p.regional_artifacts;
    if (p.psynergy) r.choices |= rc::kPsynergy;
    if (p.psynergy && p.fair_psynergy) r.choices |= rc::kFairPsynergy;
    if (p.psynergy && p.enemy_skills) r.choices |= rc::kEnemySkills;
    if (p.psynergy && p.by_class) r.choices |= rc::kByClass;
    if (p.djinn) r.choices |= rc::kDjinn;
    if (p.fair_items && (p.treasure || (p.pooled_loot && (p.weapon_finds || p.armour_finds))))
        r.choices |= rc::kFairItems;
    if (p.treasure && p.fair_shops) r.choices |= rc::kFairShops;
    if (p.coins && p.fair_coins) r.choices |= rc::kFairCoins;
    if (p.treasure) r.choices |= rc::kItems;
    if (p.treasure && p.bargains) r.choices |= rc::kBargains;
    if (p.coins) r.choices |= rc::kCoins;
    // Weapons and Armor are ticked when that kind of equipment is randomized,
    // either by Random Weapons / Armor finds or by the equipment stat shuffle.
    // Stats is ticked whenever the stat shuffle runs. A stat shuffle without
    // finds is what The Lost Age calls Weapons, and a Broken Seal run with
    // Stats on.
    if (p.weapon_finds || (e.seed && e.weapons)) r.choices |= rc::kWeapons;
    if (p.armour_finds || (e.seed && e.armour)) r.choices |= rc::kArmor;
    if (e.seed && (e.weapons || e.armour)) r.choices |= rc::kStats;
    if (e.seed && e.scaling) r.choices |= rc::kScaling;
    return r;
}

struct Sheet {
    std::string code;  // empty: no run
    std::vector<Section> sections;
};

struct State {
    const Game* game = nullptr;
    // What the sheet was written for (emulation thread).
    random_psynergy::Config psynergy;
    random_weapons::Config equipment;
    gsr::challenge::Config challenge;
    bool written = false;
    std::mutex lock;
    Sheet sheet;  // under lock
};
inline State state;

// The F1 page as a test reads it (game_report.h): each section's title and rows.
inline std::string report() {
    std::lock_guard<std::mutex> hold(state.lock);
    std::string out = "[";
    for (const Section& s : state.sheet.sections) {
        out += out.size() > 1 ? ",{\"title\":" : "{\"title\":";
        gbarecomp::companion::append_string(out, s.title);
        out += ",\"lines\":[";
        for (std::size_t i = 0; i < s.lines.size(); ++i) {
            if (i) out += ',';
            gbarecomp::companion::append_string(out, s.lines[i]);
        }
        out += "],\"grants\":[";
        for (std::size_t i = 0; i < s.grants.size(); ++i)
            out += (i ? ",[" : "[") + std::to_string(s.grants[i].level) + ',' + std::to_string(s.grants[i].id) + ']';
        out += "]}";
    }
    return out + "]";
}

inline void install(const Game& g) {
    state.game = &g;
    gbarecomp::seed_sheet = report;
}

inline std::string hero_name(gba::GbaBus& b, const Game& g, unsigned id) {
    const std::uint32_t record = g.psynergy->records + id * g.psynergy->record_size;
    const std::string name = record_name([&](std::size_t i) { return b.read8(record + static_cast<std::uint32_t>(i)); });
    if (!name.empty()) return rom_utf8(name);
    return id < g.hero_names.size() ? g.hero_names[id] : std::to_string(id);
}

// What sets a class apart from another of the same name: the elements it needs
// with their levels, strongest first ("Mercury 5"), or the item that gives it.
inline std::string class_needs(const Game& g, const std::uint8_t* record, const ItemName& item) {
    constexpr const char* kElementNames[] = {"Venus", "Mercury", "Mars", "Jupiter"};
    const std::uint32_t type = random_psynergy::class_type(record);
    if (type >= 15 && type <= 17 && g.class_items[type - 15]) return item(g.class_items[type - 15]);
    std::vector<int> elements;
    for (int e = 0; e < 4; ++e)
        if (record[4 + e]) elements.push_back(e);
    std::stable_sort(elements.begin(), elements.end(), [&](int a, int b) { return record[4 + a] > record[4 + b]; });
    std::string out;
    for (const int e : elements)
        out += (out.empty() ? "" : ", ") + std::string(gbarecomp::ui_text(kElementNames[e])) + " " + std::to_string(record[4 + e]);
    return out;
}

inline Sheet write(gba::GbaBus& b, const Game& g, const random_psynergy::Config& p,
                   const random_weapons::Config& e, const gsr::challenge::Config& challenge) {
    Sheet sheet;
    const run_code::Run run = run_of(p, e);
    // A run with no random choice (Scaled difficulty alone) has no code.
    if (run.seed == 0 || (run.choices & ~run_code::kFairBits) == 0 || !b.rom_ptr()) return sheet;
    sheet.code = run_code::spaced(run_code::encode(run));
    const random_weapons::Game& eg = *g.equipment;
    mods::TextEncoder text({b.rom_ptr(), b.rom_size()}, eg.text_table, eg.tree_table);
    const auto line = [&](std::uint32_t n) {
        std::string s;
        return text.decode(n, &s) ? rom_utf8(s) : std::string("?");
    };
    const auto spell = [&](std::uint16_t id) { return line(eg.ability_name_text + id); };
    const auto item = [&](std::uint16_t id) { return line(eg.item_name_text + id); };

    if (p.psynergy) {
        const random_psynergy::Plan plan =
            random_psynergy::make_plan(*g.psynergy, p.seed, challenge, p.fair_psynergy, p.enemy_skills,
                                       p.by_class);
        // A section "Psynergy: <whose>", a row per level.
        const auto add_section = [&](const std::string& whose,
                                     const std::vector<random_psynergy::Grant>& grants) {
            Section s;
            s.title = std::string(gbarecomp::ui_text("Psynergy")) + ": " + whose;
            s.grants = grants;
            std::string row;
            int level = -1;
            for (const auto& grant : grants) {
                if (grant.level != level) {
                    if (!row.empty()) s.lines.push_back(row);
                    level = grant.level;
                    row = std::string(gbarecomp::ui_text("Lv")) + " " + std::to_string(level) + ": ";
                } else {
                    row += ", ";
                }
                row += spell(grant.id);
            }
            if (!row.empty()) s.lines.push_back(row);
            sheet.sections.push_back(std::move(s));
        };
        for (int hero = 0; hero < g.psynergy->heroes; ++hero) {
            if (challenge.size > 0 && !gsr::challenge::picked(challenge, static_cast<std::uint8_t>(hero)))
                continue;
            const auto& grants = plan.grants[static_cast<std::size_t>(hero)];
            if (plan.by_class && grants.empty()) continue;
            add_section(hero_name(b, g, static_cast<unsigned>(hero)), grants);
        }
        // By class: each class's list, a section per class with one. Two
        // classes can have the same name (Seer) and other Psynergy: those say
        // what each needs.
        const std::uint8_t* records = random_psynergy::class_records(*g.psynergy);
        std::vector<std::pair<int, std::string>> named;
        std::map<std::string, int> times;
        for (int c = 0; plan.by_class && records && c < static_cast<int>(plan.classes.size()); ++c) {
            if (plan.classes[static_cast<std::size_t>(c)].empty()) continue;
            const std::uint32_t type = random_psynergy::class_type(random_psynergy::class_record(records, c));
            if (g.story_class_type && type == g.story_class_type) continue;
            named.emplace_back(c, line(g.class_name_text + static_cast<std::uint32_t>(c)));
            ++times[named.back().second];
        }
        for (const auto& [c, name] : named) {
            const std::string needs = times[name] > 1 ? class_needs(g, random_psynergy::class_record(records, c), item) : "";
            add_section(needs.empty() ? name : name + " (" + needs + ")", plan.classes[static_cast<std::size_t>(c)]);
        }
    }
    if (p.djinn && g.djinn) {
        // Where each Djinni is found: the spot's own Djinni, then what it gives.
        const random_djinn::Game& dg = *g.djinn;
        const std::vector<int> target = random_djinn::plan(dg, p.seed);
        const auto name = [&](random_djinn::Djinni d) {
            return line(g.djinn_name_text + d.element * 20u + d.index);
        };
        Section s{gbarecomp::ui_text("Djinn"), {}};
        for (int i = 0; i < dg.count; ++i)
            s.lines.push_back(name(dg.djinn[i]) + " -> " + name(dg.djinn[target[static_cast<std::size_t>(i)]]));
        sheet.sections.push_back(std::move(s));
    }
    if (e.seed) {
        const auto& plan = random_weapons::applied_plan();
        Section weapons{gbarecomp::ui_text("Weapons"), {}}, armour{gbarecomp::ui_text("Armor"), {}};
        for (const auto& w : plan.weapons) {
            if (w.donor == 0) continue;
            std::string row = item(w.id) + " <- " + item(w.donor) + " (";
            if (w.type == random_weapons::kWeapon) {
                row += std::string(gbarecomp::ui_text("Attack")) + " " +
                       std::to_string(random_weapons::attack_of(w.planned));
                if (w.unleash.id)
                    row += ", " + std::string(gbarecomp::ui_text("unleash")) + " " + spell(w.unleash.id);
                weapons.lines.push_back(row + ")");
            } else {
                row += std::string(gbarecomp::ui_text("Defense")) + " " +
                       std::to_string(random_weapons::defense_of(w.planned));
                if (const int a = random_weapons::attack_of(w.planned))
                    row += ", " + std::string(gbarecomp::ui_text("Attack")) + " " + std::to_string(a);
                armour.lines.push_back(row + ")");
            }
        }
        if (!weapons.lines.empty()) sheet.sections.push_back(std::move(weapons));
        if (!armour.lines.empty()) sheet.sections.push_back(std::move(armour));
    }
    if ((p.treasure || p.coins || p.weapon_finds || p.armour_finds) && g.treasure)
        g.treasure(p, sheet.sections, item);
    return sheet;
}

inline bool same(const gsr::challenge::Config& a, const gsr::challenge::Config& b) {
    return a.size == b.size && a.picks == b.picks;
}

// Once a game frame, after the randomizers' own frames (the equipment's
// pristine records are captured there).
inline void frame() {
    State& s = state;
    gba::GbaBus* b = gbarecomp::active_bus();
    if (!s.game || !b) return;
    const random_psynergy::Config p = random_psynergy::current(*s.game->psynergy);
    const random_weapons::Config e = random_weapons::current(*s.game->equipment);
    const gsr::challenge::Config c = gsr::challenge::current();
    // The equipment plan needs its pristine records, captured on its frame.
    if (e.seed && !random_weapons::state.captured) return;
    if (s.written && p == s.psynergy &&
        e.seed == s.equipment.seed && e.scaling == s.equipment.scaling &&
        e.armour == s.equipment.armour && e.weapons == s.equipment.weapons && same(c, s.challenge))
        return;
    s.psynergy = p;
    s.equipment = e;
    s.challenge = c;
    s.written = true;
    Sheet sheet = write(*b, *s.game, p, e, c);
    std::lock_guard<std::mutex> hold(s.lock);
    s.sheet = std::move(sheet);
}

// F1 > Game: the code, then the sheet behind Show.
inline void draw() {
#ifdef GBARECOMP_HAVE_IMGUI
    State& s = state;
    Sheet sheet;
    {
        std::lock_guard<std::mutex> hold(s.lock);
        if (s.sheet.code.empty()) return;
        sheet = s.sheet;
    }
    static bool shown = false;
    ImGui::Spacing();
    ImGui::Text("%s: %s", gbarecomp::ui_text("Seed"), sheet.code.c_str());
    ImGui::TextWrapped("%s", gbarecomp::ui_text(
        "Share it: typed on the New Game list, it gives the same run."));
    if (ImGui::Button(gbarecomp::ui_text(shown ? "Hide spoilers" : "Show spoilers"))) shown = !shown;
    if (!shown) return;
    for (const Section& section : sheet.sections) {
        if (!ImGui::TreeNode(section.title.c_str())) continue;
        for (const std::string& row : section.lines) ImGui::TextWrapped("%s", row.c_str());
        ImGui::TreePop();
    }
#endif
}

}  // namespace gsr::run_sheet
