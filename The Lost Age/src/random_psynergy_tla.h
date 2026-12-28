// Random Psynergy, The Lost Age's heroes: who must know what, and when each
// hero joins. The game (tla_new_game.cpp) and the seed test (The Broken Seal/
// tests/cpp/mode_plans_test.cpp) both read it here.
#pragma once
#include <array>
#include <cstdint>
#include <iterator>

#include "../../shared_game/random_psynergy.h"

namespace gsr::random_psynergy::tla {

constexpr unsigned kFelix = 4, kJenna = 5;

// The class table's records (byte-identical in all five ROMs).
constexpr int kClasses = 244;

// In the party from the first scene.
constexpr std::uint8_t kStarters = (1u << kFelix) | (1u << kJenna);

// The class-taught field Psynergy that opens puzzles: held by Felix or Jenna,
// and known from the start.
constexpr Key kKeys[] = {
    {12, kStarters}, {24, kStarters}, {33, kStarters}, {78, kStarters}, {185, kStarters},
};

constexpr int kKeyCount = static_cast<int>(std::size(kKeys));

// Story levels: Isaac's party 28; Felix, Jenna and Sheba 5; Piers 18 (the
// builder's, hero table +0x96), by id.
constexpr std::array<int, kMaxHeroes> kJoinLevels = {28, 28, 28, 28, 5, 5, 5, 18};

}  // namespace gsr::random_psynergy::tla
