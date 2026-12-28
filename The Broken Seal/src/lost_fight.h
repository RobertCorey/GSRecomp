#pragma once
#include <algorithm>
#include <cstdint>
#include <string>
#include "../../shared_game/menu_text.h"

// The first night's fight against the two strangers in Vale is meant to be
// lost: the story goes on the same way whoever wins, but the strangers have
// 2600 and 3000 HP. With Infinite HP on nobody falls and it goes on for hours,
// so the fight says why, and where to switch the cheat off. The Lost Age has
// one such fight too, Isaac and Ivan against Agatio and Karst in Jupiter
// Lighthouse; there each hit fells its target whatever its HP, and it ends.
//
// While a battle runs the room at 0x02000400 is 0x1FE and the "entrance"
// after it the enemy formation: 5, asked for by Vale's plaza alone.
namespace gsr::lost_fight {

constexpr std::uint32_t kRoom = 0x02000400u;
constexpr std::uint32_t kStrangers = 0x000501FEu;  // both halfwords

// The top left corner, which nothing else uses in a battle: the party's window
// begins at x 136 and the description of a Psynergy at y 40. So three lines of
// at most 120 pixels, a tile high each like the party's, or two of the 12-pixel
// Japanese and Chinese letters. shared_game/*_menu.h has the other languages.
constexpr const char* kWarning =
    "You're meant to lose.\nTurn off Infinite HP:\nSettings, Cheats.";
constexpr int kTiles = 17, kRows = 5;

template <typename Draw>
void paint(Draw& draw, int x, int y) {
    const std::string text = gsr::menu_text(kWarning);
    for (std::size_t from = 0; from < text.size(); y += gsr::wide_text() ? 12 : 8) {
        const std::size_t end = std::min(text.find('\n', from), text.size());
        draw(text.substr(from, end - from), x, y);
        from = end + 1;
    }
}

}  // namespace gsr::lost_fight
