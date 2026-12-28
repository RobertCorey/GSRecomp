#pragma once
#include <string>

namespace gbarecomp {
// What a game's own windows would show now, as JSON, for the debug server's
// "game_report" (a test has no windows to look at); null when a game has none.
inline std::string (*game_report)() = nullptr;
} // namespace gbarecomp
