// Import from an older version (launcher/previous_version_import.h), on two made-up release folders; no ROM, no window. The player's
// files come over, what is already here stays, a save and its savestates stay together, and the old folder is only read.
#define SDL_MAIN_HANDLED  // main stays main on Windows
#include "../../../launcher/previous_version_import.h"

#include <cstdio>
#include <map>
#include <random>

namespace {

namespace fs = std::filesystem;
namespace pv = gsr_collection::previous_version;

int g_failed = 0;
void check(bool ok, const std::string& what) {
    if (ok) return;
    ++g_failed;
    std::fprintf(stderr, "FAIL %s\n", what.c_str());
}

void write(const fs::path& path, const std::string& text) {
    fs::create_directories(path.parent_path());
    std::ofstream(path, std::ios::binary) << text;
}
std::map<std::string, std::string> files(const fs::path& root) {
    std::map<std::string, std::string> out;
    for (const auto& entry : fs::recursive_directory_iterator(root))
        if (entry.is_regular_file()) {
            std::ifstream in(entry.path(), std::ios::binary);
            out[entry.path().lexically_relative(root).generic_string()] = {std::istreambuf_iterator<char>(in), {}};
        }
    return out;
}
void release(const fs::path& root) {
    for (const char* game : {"The Broken Seal", "The Lost Age"}) fs::create_directories(root / "games" / game);
    write(root / "Music/README.txt", "of release " + root.filename().string());
}
pv::Result import(const fs::path& from, const fs::path& to) {
    return pv::import_files(from, to, [](const std::string&) {});
}

void run(const fs::path& base) {
    const fs::path old = base / "old/Golden Sun Recompiled", now = base / "new";
    release(old);
    release(now);
    write(old / "ROMs/one.gba", "rom");
    write(old / "Saves/The Broken Seal.sav", "old save");
    write(old / "Saves/The Broken Seal.sav4-9", "old files 4 to 9");
    write(old / "Saves/The Lost Age.sav", "old second save");
    write(old / "Controls/pad.ini", "pad");
    write(old / "games/The Broken Seal/game_options.ini", "Autosave=1\n");
    write(old / "games/The Broken Seal/local/launcher-rom.txt", "/somewhere/else/ROMs/one.gba\n");
    const auto before = files(old);

    check(pv::first_start(now), "a fresh release is not seen as one");
    check(!pv::first_start(old), "a used release is seen as fresh");
    check(pv::find_version(base / "old", now) == fs::canonical(old), "the folder inside the picked one is not found");
    for (const auto& wrong : {now, base}) {                  // itself, and a folder without a release
        bool refused = false;
        try { pv::find_version(wrong, now); } catch (const std::exception&) { refused = true; }
        check(refused, "taken for an older version: " + wrong.filename().string());
    }

    const auto result = import(old, now);
    auto have = files(now);
    for (const char* name : {"ROMs/one.gba", "Saves/The Broken Seal.sav", "Saves/The Broken Seal.sav4-9", "Saves/The Lost Age.sav",
                             "Controls/pad.ini", "games/The Broken Seal/game_options.ini"})
        check(have.count(name) && have[name] == before.at(name), std::string("did not come over: ") + name);
    check(result.copied == 6 && result.kept.empty(), "first import: " + std::to_string(result.copied) + " copied, " +
          std::to_string(result.kept.size()) + " kept");
    check(have["Music/README.txt"] == "of release new", "a file of this release was replaced");
    check(have["games/The Broken Seal/local/launcher-rom.txt"].find((now / "ROMs" / "one.gba").string()) == 0,
          "the ROM last used is not the copy in this release");
    check(!pv::first_start(now), "asked again after an import");

    const auto again = import(old, now);
    check(again.copied == 0 && again.kept.empty() && files(now) == have, "a second import changes something");

    // Played on since in the first game: none of its old progress may come, also not the part that is missing here.
    write(now / "Saves/The Broken Seal.sav", "newer save");
    fs::remove(now / "Saves/The Broken Seal.sav4-9");
    fs::remove(now / "Saves/The Lost Age.sav");
    write(now / "Controls/pad.ini", "newer pad");
    const auto third = import(old, now);
    have = files(now);
    check(have["Saves/The Broken Seal.sav"] == "newer save", "a newer save was replaced");
    check(!have.count("Saves/The Broken Seal.sav4-9"), "an old save's files 4 to 9 came to a newer save");
    check(have["Saves/The Lost Age.sav"] == "old second save", "the other game's save did not come");
    check(have["Controls/pad.ini"] == "newer pad", "newer controls were replaced");
    check(third.copied == 1 && third.kept.size() == 2, "third import: " + std::to_string(third.copied) + " copied, " +
          std::to_string(third.kept.size()) + " kept");
    check(files(old) == before, "the old folder was changed");
}

// Stopped before one of its files, in folders with accents and Japanese letters: what came is whole, and importing once more
// brings the rest, with each save's own parts.
void stopped(const fs::path& base) {
    const fs::path old = base / fs::path(u8"vieux é 黄金の太陽"), now = base / fs::path(u8"neu ü 新");
    release(old);
    release(now);
    std::map<std::string, std::string> want;
    for (const char* name : {"ROMs/one.gba", "Controls/pad.ini", "Saves/The Broken Seal.sav", "Saves/The Broken Seal.sav4-9",
                             "Saves/The Lost Age.sav", "games/The Lost Age/game_options.ini"})
        write(old / name, want[name] = std::string("old ") + name);
    for (const char* blocked : {"Saves/The Broken Seal.sav4-9", "Saves/The Lost Age.sav", "games/The Lost Age/game_options.ini"}) {
        fs::remove_all(now);
        release(now);
        try {
            pv::import_files(old, now, [&](const std::string& name) { if (name == blocked) throw std::runtime_error("stopped"); });
            check(false, std::string("never came to ") + blocked);
        } catch (const std::exception&) {}
        for (const auto& [name, text] : files(now))
            check(name == "Music/README.txt" || (want.count(name) && text == want[name]), "left after a stopped import: " + name);
        const auto rest = import(old, now);
        const auto have = files(now);
        for (const auto& [name, text] : want)
            check(have.count(name) && have.at(name) == text, "still missing after importing again: " + name);
        check(rest.kept.empty(), std::string("the rest was taken for another player's files: ") + blocked);
    }
}

// Files from a disc or a backup are often write-protected: their copies come over, keep their time, and can be written.
void write_protected(const fs::path& base) {
    const fs::path old = base / "protected", now = base / "from protected";
    release(old);
    release(now);
    const auto all_write = fs::perms::owner_write | fs::perms::group_write | fs::perms::others_write;
    const char* const names[] = {"ROMs/one.gba", "Saves/The Broken Seal.sav", "games/The Broken Seal/game_options.ini"};
    for (const char* name : names) {
        write(old / name, std::string("old ") + name);
        fs::permissions(old / name, all_write, fs::perm_options::remove);
    }
    const auto result = import(old, now);
    check(result.copied == 3, "write-protected files: " + std::to_string(result.copied) + " of 3 copied");
    for (const char* name : names) {
        check((fs::status(old / name).permissions() & all_write) == fs::perms::none, std::string("protection taken off the old file: ") + name);
        std::error_code ec;
        const auto age = fs::last_write_time(now / name, ec) - fs::last_write_time(old / name);
        check(!ec && age < std::chrono::seconds(2) && age > -std::chrono::seconds(2), std::string("another time: ") + name);
        write(now / name, "newer");
        check(files(now)[name] == "newer", std::string("the copy can't be written: ") + name);
        fs::permissions(old / name, fs::perms::owner_write, fs::perm_options::add);  // or Windows can't clean up
    }
}

}  // namespace

int main(int, char**) {
    const fs::path root = fs::temp_directory_path() / ("gsr-previous-version-test-" + std::to_string(std::random_device{}()));
    try {
        fs::create_directories(root);
        run(fs::canonical(root));
        stopped(fs::canonical(root));
        write_protected(fs::canonical(root));
    } catch (const std::exception& e) { check(false, e.what()); }
    std::error_code ignored;
    fs::remove_all(root, ignored);
    if (!g_failed) std::puts("Import from an older version: ok");
    return g_failed != 0;
}
