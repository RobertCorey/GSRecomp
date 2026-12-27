// The player's files as the launcher moves them (launcher/collection_storage.h): progress an older version kept beside the ROM goes to
// Saves, and a ROM chosen elsewhere brings its saves along. Nothing of the player's is ever lost: of two different files with one
// name the newer is used, or on import the one already there, and the other one kept. The files are made here; no ROM.
#include "../../../launcher/collection_storage.h"

#include <chrono>
#include <cstdio>
#include <iterator>
#include <map>
#include <random>
#include <string>

namespace gsr_launcher {
// Any file that says so is taken for the clean ROM of the USA and Europe.
bool sha1_file(const std::filesystem::path& path, std::string* out) {
    std::ifstream in(path, std::ios::binary);
    std::string word;
    in >> word;
    *out = word == "clean1" ? kGames[0].rom_sha1s[0] : word == "clean2" ? kGames[1].rom_sha1s[0] : "0";
    return true;
}
}  // namespace gsr_launcher

#ifdef __ANDROID__
namespace gsr_android {
// The app asks Java for it. Here there is no app, so no folder is the app's own link.
std::filesystem::path shared_root() { return {}; }
}  // namespace gsr_android
#endif

namespace {

namespace fs = std::filesystem;
namespace gc = gsr_collection;
using Files = std::map<std::string, std::string>;       // every file below a folder, and what it says

int g_failed = 0;
void check(bool ok, const std::string& what) {
    if (ok) return;
    ++g_failed;
    std::fprintf(stderr, "FAIL %s\n", what.c_str());
}

void write(const fs::path& path, const std::string& text, int age_hours) {
    fs::create_directories(path.parent_path());
    std::ofstream(path, std::ios::binary | std::ios::trunc) << text;
    fs::last_write_time(path, fs::file_time_type::clock::now() - std::chrono::hours(age_hours));
}
Files all(const fs::path& root) {
    Files out;
    for (const auto& e : fs::recursive_directory_iterator(root)) {
        if (!e.is_regular_file()) continue;
        std::ifstream in(e.path(), std::ios::binary);
        out[e.path().lexically_relative(root).generic_string()] = std::string(std::istreambuf_iterator<char>(in), {});
    }
    return out;
}
void same(const Files& have, const Files& want, const std::string& what) {
    for (const auto& [name, text] : want)
        check(have.count(name) && have.at(name) == text, what + ": " + name + (have.count(name) ? " says " + have.at(name) : " is gone"));
    for (const auto& [name, text] : have) check(want.count(name) != 0, what + ": " + name + " is left over");
}

void update(const fs::path& root, int game) {
    const std::string name = gsr_launcher::kGames[game].stem, other = gsr_launcher::kGames[1 - game].stem;
    const auto files = gc::managed_paths(root, name, 0);
    const std::string rom = "ROMs/" + name, save = "Saves/" + name, kept = "Saves/Imported/" + name + "/" + name;
    std::string error;
    const auto begin = [&] { fs::remove_all(root); fs::create_directories(root); };
    const auto sync = [&](const std::string& what, const Files& want) {
        check(gc::sync_legacy_states(files, error), what + ": " + error);
        same(all(root), want, what);
        check(gc::sync_legacy_states(files, error), what + ", again: " + error);
        same(all(root), want, what + ", again");
    };

    begin();
    sync(name + ", nothing there", {});

    // All of it beside the ROM; the other game's files, notes and the ROM itself stay.
    for (const char* end : {".gba", ".sav", ".sav4-9", ".state", ".state1", ".state10", ".ss3", ".gba.state2"})
        write(root / (rom + end), std::string("old") + end, 48);
    write(root / (rom + ".txt"), "notes", 48);
    write(root / ("ROMs/" + other + ".sav"), "other", 48);
    const auto time = fs::last_write_time(root / (rom + ".sav"));
    sync(name + ", beside the ROM",
         {{rom + ".gba", "old.gba"}, {rom + ".txt", "notes"}, {"ROMs/" + other + ".sav", "other"}, {save + ".sav", "old.sav"},
          {save + ".sav4-9", "old.sav4-9"}, {save + ".state", "old.state"}, {save + ".state1", "old.state1"},
          {save + ".state10", "old.state10"}, {save + ".ss3", "old.ss3"}, {save + ".state2", "old.gba.state2"}});
    check(fs::last_write_time(files.save) == time, name + ", beside the ROM: the save has another date");

    // In both places: the newer one is used, the older one kept.
    begin();
    write(root / (rom + ".sav"), "newer", 1);
    write(root / (save + ".sav"), "older", 2);
    write(root / (rom + ".state1"), "older state", 9);
    write(root / (save + ".state1"), "newer state", 8);
    write(root / (rom + ".state2"), "twice", 5);
    write(root / (save + ".state2"), "twice", 6);
    sync(name + ", in both places", {{save + ".sav", "newer"}, {kept + ".sav", "older"}, {save + ".state1", "newer state"},
                                     {kept + ".state1", "older state"}, {save + ".state2", "twice"}});
    // Once more with another one: those kept before stay too.
    write(root / (rom + ".sav"), "newest", 0);
    sync(name + ", in both places twice", {{save + ".sav", "newest"}, {kept + ".sav", "older"}, {kept + " (1).sav", "newer"},
                                           {save + ".state1", "newer state"}, {kept + ".state1", "older state"}, {save + ".state2", "twice"}});

    // It cannot be moved: it stays, and the launcher is told so.
    begin();
    write(root / (rom + ".sav"), "old", 1);
    write(root / "Saves", "a file in the place of the folder", 1);
    check(!gc::sync_legacy_states(files, error) && !error.empty(), name + ", no Saves folder possible: nothing is said");
    same(all(root), {{rom + ".sav", "old"}, {"Saves", "a file in the place of the folder"}}, name + ", no Saves folder possible");
}

void import(const fs::path& root, int game) {
    const std::string name = gsr_launcher::kGames[game].stem, clean = game ? "clean2" : "clean1";
    const std::string rom = "own/ROMs/" + name + ".gba", save = "own/Saves/" + name, kept = "own/Saves/Imported/" + name + "/My Game";
    const auto own = root / "own", from = root / "games" / "roms";
    std::string error;
    gc::ManagedFiles out;
    fs::remove_all(root);
    write(from / "My Game.gba", clean, 100);
    write(from / "My Game.sav", "emulator", 1);
    write(from / "My Game 2.sav", "another game", 1);
    write(root / "games" / "States" / "My Game.state1", "emulator state", 1);
    Files want = all(root);
    want.insert({{rom, clean}, {save + ".sav", "emulator"}, {save + ".state1", "emulator state"}});
    check(gc::import_selected_rom(own, from / "My Game.gba", name, out, error, 0), name + ", import: " + error);
    same(all(root), want, name + ", import");

    // Played on since, then the same ROM chosen again: the progress here stays, although the file there is newer.
    write(root / (save + ".sav"), "played on", 5);
    want[save + ".sav"] = "played on";
    want[kept + ".sav"] = "emulator";
    for (const char* time : {"", " a third time"}) {
        check(gc::import_selected_rom(own, from / "My Game.gba", name, out, error, 0), name + ", import again" + time + ": " + error);
        same(all(root), want, name + ", import again" + time);
    }

    // A patched ROM keeps its progress apart.
    write(from / "Patch.gba", "patched", 3);
    want["games/roms/Patch.gba"] = "patched";
    want["own/ROMs/" + name + " [Patch].gba"] = "patched";
    check(gc::import_selected_rom(own, from / "Patch.gba", name, out, error, 0), name + ", patched: " + error);
    check(out.save == own / "Saves" / (name + " [Patch].sav"), name + ", patched: it saves into " + out.save.string());
    same(all(root), want, name + ", patched");

    // Not a file, or something else in its place: nothing changes.
    check(!gc::import_selected_rom(own, from, name, out, error, 0) && !error.empty(), name + ", a folder is taken as ROM");
    write(root / rom, "another ROM", 1);
    want[rom] = "another ROM";
    check(!gc::import_selected_rom(own, from / "My Game.gba", name, out, error, 0) && !error.empty(), name + ", another ROM is overwritten");
    same(all(root), want, name + ", refused");
}

}  // namespace

int main() {
    const fs::path root = fs::temp_directory_path() / ("gsr-collection-storage-test-" + std::to_string(std::random_device{}()));
    try {
        for (int game : {0, 1}) { update(root, game); import(root, game); }
    } catch (const std::exception& e) { check(false, e.what()); }
    std::error_code ignored;
    fs::remove_all(root, ignored);
    if (!g_failed) std::puts("The player's files: ok");
    return g_failed != 0;
}
