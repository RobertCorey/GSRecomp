// Choosing a ROM in the launcher (launcher/collection_rom.h): the right one is copied, remembered and not asked for again; a wrong or damaged
// one is refused in words, and whatever was there before stays as it was. The files are made here; no ROM. Mac only: the file window
// is answered in the place of mac_host.mm.
#include "../../../launcher/collection_rom.h"

#include <cstdio>
#include <random>

namespace fs = std::filesystem;
namespace gc = gsr_collection;

namespace gsr_launcher {
// A file of 1024 bytes that begins with "clean" is that game's ROM of the USA and Europe, with "german" the German one; "short" is a clean one
// once it has 16 MiB.
bool sha1_file(const fs::path& path, std::string* out) {
    std::ifstream in(path, std::ios::binary);
    std::string head(0xB0, '\0');
    in.read(head.data(), 0xB0);
    if (!in.is_open() || in.bad()) return false;
    const auto& game = kGames[head.substr(0xAC, 3) == kGames[1].header_code];
    std::error_code ec;
    const auto size = fs::file_size(path, ec);
    if ((head.starts_with("clean") && size == 1024) || (head.starts_with("short") && size == 0x01000000)) *out = game.rom_sha1s[0];
    else if (head.starts_with("german") && size == 1024) *out = game.rom_sha1s[1];
    else *out = "0000";
    return true;
}
}  // namespace gsr_launcher

namespace gsr_mac {
fs::path g_answer;  // what the player picks in the file window; empty: Cancel
int g_asked = 0;
fs::path pick_file(const std::string&, const fs::path&, const std::vector<std::string>&) { ++g_asked; return g_answer; }
}  // namespace gsr_mac

namespace {

int g_failed = 0;
void check(bool ok, const std::string& what) {
    if (ok) return;
    ++g_failed;
    std::fprintf(stderr, "FAIL %s\n", what.c_str());
}

std::string read(const fs::path& path) {
    std::ifstream in(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}

fs::path rom(const fs::path& path, const std::string& kind, int game, std::size_t size = 1024) {
    std::string text(size, '.');
    text.replace(0, std::min(kind.size(), size), kind.substr(0, size));
    if (size >= 0xB0) text.replace(0xAC, 3, gsr_launcher::kGames[game].header_code);
    fs::create_directories(path.parent_path());
    std::ofstream(path, std::ios::binary | std::ios::trunc) << text;
    return path;
}

void run(const fs::path& top, int game) {
    const auto& identity = gsr_launcher::kGames[game];
    const std::string name = identity.stem;
    const fs::path root = top / "collection", from = top / "downloads", own = root / "ROMs" / (name + ".gba"),
                   note = gsr_session::game_root(root, game) / "local" / "launcher-rom.txt", save = root / "Saves" / (name + ".sav");
    fs::path chosen;
    std::string error;
    fs::remove_all(top);
    fs::create_directories(root);
    // Asks for the game's ROM and answers with this file.
    const auto play = [&](const fs::path& answer) {
        gsr_mac::g_answer = answer;
        gsr_mac::g_asked = 0;
        return gc::prepare_rom(nullptr, root, game, chosen, error);
    };
    // Every wrong file is refused, says so with these words, and leaves this ROM and note behind.
    const auto refused = [&](const std::string& when, const std::string& rom_before, const std::string& note_before) {
        const struct { const char* what; fs::path file; std::string says; } files[] = {
            {"nothing picked", {}, ""},
            {"the other game's", rom(from / "other.gba", "clean", 1 - game), std::string("That is a ") + gsr_launcher::kGames[1 - game].stem},
            {"the German one", rom(from / "german.gba", "german", game), "is set to"},
            {"a damaged one", rom(from / "damaged.gba", "damaged", game), "Found SHA-1"},
            {"one cut off", rom(from / "cut.gba", "cut", game, 100), "Found SHA-1"},
            {"an empty one", rom(from / "empty.gba", "", game, 0), "Found SHA-1"},
            {"a folder", from, "could not be opened"},
            {"one that is gone", from / "gone.gba", "could not be opened"}};
        for (const auto& f : files) {
            const std::string what = name + ", " + when + ", " + f.what + ": ";
            check(!play(f.file) && chosen.empty(), what + "taken");
            check(gsr_mac::g_asked == 1, what + "the file window opened " + std::to_string(gsr_mac::g_asked) + " times");
            check(f.says.empty() ? error.empty() : error.find(f.says) != std::string::npos, what + "it says '" + error + "'");
            check(read(own) == rom_before && read(note) == note_before, what + "the ROM or note of before is changed");
            check(!fs::exists(root / "local" / "padded-rom.gba"), what + "a padded copy is left behind");
        }
    };
    refused("the first time", "", "");
    check(!fs::exists(own), name + ": a refused ROM is copied");

    const auto good = rom(from / "good.gba", "clean", game);
    const std::string bytes = read(good), written = own.string() + "\n";
    check(play(good) && chosen == own && read(own) == bytes && read(note) == written, name + ", the right one: " + error);
    std::ofstream(save, std::ios::binary) << "progress";
    fs::remove(good);
    check(play({}) && gsr_mac::g_asked == 0 && chosen == own, name + ", the next time, the download gone: asked again. " + error);
    fs::remove(note);
    check(play({}) && gsr_mac::g_asked == 0 && read(note) == written, name + ", the note gone: asked again. " + error);
    std::ofstream(note, std::ios::binary | std::ios::trunc) << "/no/such/rom.gba\n";
    check(play({}) && gsr_mac::g_asked == 0 && read(note) == written, name + ", the note wrong: asked again. " + error);

    // The launcher's own copy gets damaged: it is not played, and picking the right one again says what to do.
    rom(own, "rotten", game);
    refused("its copy damaged", read(own), written);
    rom(good, "clean", game);
    check(!play(good) && error.find("Move it aside") != std::string::npos, name + ", its copy damaged, the right one again: '" + error + "'");
    fs::remove(own);
    check(play(good) && read(own) == bytes, name + ", its damaged copy moved aside: " + error);
    check(read(save) == "progress", name + ": the save is no longer the same");

    // A patcher left it short of 16 MiB: the launcher fills it up.
    fs::remove(own);
    fs::remove(good);
    check(play(rom(from / "short.gba", "short", game, 0x00FFFFFF)) && fs::file_size(own) == 0x01000000, name + ", one byte short: " + error);
}

}  // namespace

int main() {
    const fs::path top = fs::temp_directory_path() / ("gsr-choose-rom-test-" + std::to_string(std::random_device{}()));
    try { for (int game : {0, 1}) run(top, game); } catch (const std::exception& e) { check(false, e.what()); }
    std::error_code ignored;
    fs::remove_all(top, ignored);
    if (!g_failed) std::puts("Choosing a ROM: ok");
    return g_failed != 0;
}
