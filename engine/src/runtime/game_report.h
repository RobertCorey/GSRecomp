#pragma once
#include <string>

namespace gbarecomp {
// What a game's own windows would show now, as JSON, for the debug server's
// "game_report" (a test has no windows to look at); null when a game has none.
inline std::string (*game_report)() = nullptr;
// The same for the seed's spoiler sheet: "seed_sheet".
inline std::string (*seed_sheet)() = nullptr;
// One change of the save editor (F1 > Cheats), done with the next frame:
// "save_editor", by its operation, hero and value.
inline bool (*save_editor_request)(const std::string& op, unsigned hero, unsigned value) = nullptr;
} // namespace gbarecomp
