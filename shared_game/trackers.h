// The trackers both games show (djinn_tracker.h, treasure_tracker.h): one
// install and one per-frame sample for each runner, which passes its game's
// tables (trackers_tbs.h; The Lost Age's src/tla_trackers.cpp).
#pragma once
#include "companion_bridge.h"
#include "djinn_tracker.h"
#include "game_report.h"
#include "treasure_tracker.h"
#include "tracker_text.h"
#include <cstddef>
#include <cstdint>

namespace gsr::trackers {

#ifdef GBARECOMP_HAVE_IMGUI
// The phone's Trackers page: both trackers at once, the Djinn beside the
// treasure list (above it when the phone is upright). The list scrolls with
// the finger; the Djinn fill their half.
inline void draw_page() {
    const ImGuiStyle& style = ImGui::GetStyle();
    const ImVec2 avail = ImGui::GetContentRegionAvail();
    const bool wide = avail.x >= avail.y;
    const float gap = style.ItemSpacing.x * 2;
    const ImVec2 djinn(wide ? (avail.x - gap) * 0.5f : avail.x, wide ? avail.y : (avail.y - gap) * 0.5f);
    ImGui::BeginChild("##DjinnPage", djinn, ImGuiChildFlags_None,
                      ImGuiWindowFlags_NoScrollbar | ImGuiWindowFlags_NoScrollWithMouse);
    djinn_tracker::draw_page();
    ImGui::EndChild();
    if (wide) ImGui::SameLine(0, gap);
    else ImGui::Dummy(ImVec2(0, gap - style.ItemSpacing.y * 2));
    ImGui::BeginChild("##TreasurePage", ImVec2(0, 0));
    treasure_tracker::draw_page();
    ImGui::EndChild();
}

// What both windows would show now, for a test (game_report.h), as JSON:
// each Djinni of the list, and each treasure with its place.
inline std::string report() {
    using gbarecomp::companion::append_string;
    if (!djinn_tracker::game || !treasure_tracker::game) return "null";
    const auto& dg = *djinn_tracker::game;
    const auto& tg = *treasure_tracker::game;
    const auto found = djinn_tracker::found_now(dg);
    std::string out = "{\"djinn_title\":";
    append_string(out, djinn_tracker::title(dg, found));
    out += ",\"djinn\":[";
    for (std::size_t i = 0; i < found.shows.size(); ++i) {
        const auto e = i / static_cast<std::size_t>(dg.per_element), n = i % static_cast<std::size_t>(dg.per_element);
        out += tracker_text::format("%s{\"flag\":%u,\"shows\":%u,\"have\":%u,\"name\":", i ? "," : "", unsigned(0x30 + e * 20 + n),
            unsigned(0x30 + found.shows[i] / dg.per_element * 20 + found.shows[i] % dg.per_element), (found.have[e] >> n) & 1u);
        append_string(out, tracker_text::name(dg.djinn[static_cast<std::size_t>(found.shows[i])].name));
        out += ",\"where\":";
        append_string(out, tracker_text::route(dg.djinn[i].location));
        out += '}';
    }
    const auto counts = treasure_tracker::counts_now(tg);
    out += "],\"treasure_title\":";
    append_string(out, treasure_tracker::title(counts));
    out += tracker_text::format(",\"here\":%d,\"places\":[", counts.here);
    for (std::size_t p = 0; p < tg.places.size(); ++p) {
        if (p) out += ',';
        append_string(out, tracker_text::name(tg.places[p]));
    }
    out += "],\"treasures\":[";
    for (std::size_t i = 0; i < treasure_tracker::all.size(); ++i) {
        const auto& t = treasure_tracker::all[i];
        out += tracker_text::format("%s{\"place\":%u,\"flag\":%u,\"sub\":%u,\"reward\":%u,\"line\":", i ? "," : "", t.place, t.flag, t.sub,
                                    treasure_tracker::rewards[i].load(std::memory_order_relaxed));
        append_string(out, treasure_tracker::row_text(tg, i, true));
        out += '}';
    }
    return out + "]}";
}
#endif

// Once at startup, after anything else that installs extra ImGui drawing.
// A computer shows each tracker in its own window, switched on under F1 >
// Game. A phone's screen is the game and its buttons, so there both are one
// page of the menu, always there: menu button, then Trackers.
inline void install(const djinn_tracker::Game& djinn, const treasure_tracker::Game& treasure,
                    const tracker_text::Config& text) {
    tracker_text::config = &text;
    djinn_tracker::install(djinn);
    treasure_tracker::install(treasure);
#ifdef GBARECOMP_HAVE_IMGUI
    gbarecomp::game_report = report;
#if defined(__ANDROID__)
    gbarecomp::config_ui_set_trackers_page(draw_page);
#else
    tracker_window::chain(djinn_tracker::window, djinn_tracker::draw);
    tracker_window::chain(treasure_tracker::window, treasure_tracker::draw);
#endif
#endif
}

// Emulation thread, once per frame.
inline void sample(const std::uint8_t* ewram, const std::uint8_t* rom, std::size_t rom_size,
                   unsigned (*planned_reward)(unsigned), unsigned (*planned_gift)(unsigned, unsigned)) {
    if (rom && tracker_text::config && !tracker_text::ready.load(std::memory_order_relaxed)) {
        const auto& text = *tracker_text::config;
        const auto* djinn = djinn_tracker::game;
        const auto* treasure = treasure_tracker::game;
        if (djinn && treasure && text.language < 5 &&
            text.names.djinn.size() == std::size_t(djinn_tracker::kElements * djinn->per_element) &&
            text.names.places.size() == treasure->places.size()) {
            mods::TextEncoder decoder({rom, rom_size}, text.text_table, text.tree_table);
            for (std::size_t i = 0; i < text.names.djinn.size(); ++i)
                tracker_text::add(decoder, djinn->djinn[i].name, text.names.djinn[i]);
            for (std::size_t i = 0; i < text.names.places.size(); ++i)
                tracker_text::add(decoder, treasure->places[i], text.names.places[i]);
            for (const auto& token : text.names.tokens)
                tracker_text::add(decoder, token.english, token.ids);
            for (unsigned item = 1; item < text.item_count; ++item)
                tracker_text::add_reward(decoder, text.item_text + item);
            for (const auto& t : treasure->treasures)
                if (t.sub == treasure_tracker::kTablet)
                    tracker_text::add_reward(decoder, text.ability_text + t.reward);
        } else std::fprintf(stderr, "[trackers] invalid localized-name table\n");
        tracker_text::ready.store(true, std::memory_order_release);
    }
    djinn_tracker::sample(ewram, rom, rom_size);
    treasure_tracker::sample(ewram, rom, rom_size, planned_reward, planned_gift);
}

} // namespace gsr::trackers
