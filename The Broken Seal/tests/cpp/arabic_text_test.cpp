// The letters of the Arabic patches (shared_game/arabic_text.h), without a ROM: what it takes from a game's line comes back when the
// line is handed to the game, our English lines have only letters that the patches' fonts still have or that we draw, and other ROMs
// are left alone. Whether an Arabic line reads well takes a patched ROM and a reader.
#include <cstdio>
#include <cstring>
#include <set>
#include <string>
#include <vector>

#include "arabic_text.h"

namespace at = gsr::arabic_text;

static int failures = 0;
static void require(bool ok, const std::string& what) {
    if (!ok && ++failures <= 10) std::fprintf(stderr, "FAILED: %s\n", what.c_str());
}

int main() {
    std::string all;
    for (unsigned c = 0x20; c < 0x100; ++c) all += static_cast<char>(c);
    require(at::from_game(all) == all && at::to_game(all) == all && at::native_line(all) == all && at::reading_order("ab") == "ab",
            "a ROM without the patch is changed");

    for (const at::Layout* layout : {&at::kBrokenSeal, &at::kLostAge}) {
        at::layout = layout;
        const std::string which = layout == &at::kBrokenSeal ? "The Broken Seal: " : "The Lost Age: ";
        require(std::strlen(layout->missing) == std::strlen(layout->instead), which + "a sign has no stand-in");
        // The codes after the low letters: "..." and five spaces, of which the third is the narrow one.
        const unsigned dots = at::kFirstLow + layout->low_letters;
        std::set<std::string> texts;
        for (unsigned c = 0x20; c < 0x100; ++c) {
            bool moved_to = false;
            for (unsigned i = 0; i <= layout->low_letters; ++i) moved_to |= c == at::kMoved[i];
            const std::string code(1, static_cast<char>(c)), text = at::from_game(code);
            if (c == dots) require(text == "...", which + "the dots are \"" + text + '"');
            else if (c > dots && c <= dots + 5 && c != at::moved_from(0)) require(text == " ", which + "a wide space is \"" + text + '"');
            else if (!moved_to) {                           // those codes are in no line of either patch
                require(at::to_game(text) == code, which + "code " + std::to_string(c) + " does not come back");
                require(texts.insert(text).second, which + "code " + std::to_string(c) + " looks like another");
            }
        }
        require(at::from_game("\x19" "b" "b") == "\x19" "b" + at::from_game("b"), which + "an icon's number is taken for a letter");
        const std::string line = at::native_line("The quick brown fox jumps over 13 lazy dogs: @#&=[\\]^{|}~");
        for (const char c : line)
            require(!(c >= 'a' && c <= 'z') && !std::strchr(layout->missing, c), which + "the game's font lacks '" + c + '\'');
        require(at::reading_order(at::reading_order("abc")) == "abc" && at::reading_order("abc") == "cba", which + "the order of a line");

        // The menu font: every missing or small letter gets a picture and a width, the moved letters keep theirs, all others stay.
        std::vector<std::uint8_t> tiles(256 * 32), was;
        std::vector<std::uint8_t> advances(256 - 0x20), before;
        for (unsigned c = 0; c < 256; ++c) std::memset(&tiles[c * 32], c == 0x20 ? 0 : static_cast<int>(c), 32);
        for (unsigned c = 0x20; c < 256; ++c) advances[c - 0x20] = static_cast<std::uint8_t>(c);
        was = tiles, before = advances;
        at::complete_tiles(tiles.data(), 1, 2);
        at::complete_advances(advances.data());
        for (unsigned c = 0x20; c < 256; ++c) {
            unsigned from = c;
            for (unsigned i = 0; i <= layout->low_letters; ++i) if (c == at::kMoved[i]) from = at::moved_from(i);
            const std::string name = which + "the picture of code " + std::to_string(c);
            if (c < 0x7F && ((c >= 'a' && c <= '~') || (c > 0x20 && std::strchr(layout->missing, static_cast<int>(c))))) {
                bool ink = false;
                for (unsigned i = 0; i < 32; ++i) ink |= (tiles[c * 32 + i] & 15) == 1 || tiles[c * 32 + i] >> 4 == 1;
                require(ink && advances[c - 0x20] >= 2 && advances[c - 0x20] <= 9, name + " is missing");
            } else {
                require(!std::memcmp(&tiles[c * 32], &was[from * 32], 32) && advances[c - 0x20] == before[from - 0x20], name + " is another");
            }
        }
    }

    std::set<unsigned> codes;                               // a name carried into The Lost Age: no two letters become one
    for (unsigned c = 0x61; c < 0x100; ++c)
        if (c <= 0x69 || (c >= 0xA5 && c != 0xDE && c != 0xDF))
            require(codes.insert(at::lost_age_code(static_cast<unsigned char>(c))).second, "two letters of a name become one");
    require(at::lost_age_name("Isaac") == "ISAAC", "a name from another ROM gets capitals");
    if (failures) return 1;
    std::puts("The Arabic letters are what they should be.");
}
