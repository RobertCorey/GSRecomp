// The game's own writing thread (engine/src/gba/file_writer.h): in order, the newest settings count, reading what still waits, and everything
// is on the disk when the program ends.
#include "file_writer.h"

#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <random>
#include <string>
#include <thread>

#ifndef _WIN32
#include <cerrno>
#include <fcntl.h>
#include <unistd.h>
#endif

namespace fs = std::filesystem;
namespace {
int g_failed = 0;
void check(bool ok, const char* what) {
    if (ok) return;
    ++g_failed;
    std::fprintf(stderr, "FAIL %s\n", what);
}
std::string read(const fs::path& path) {
    std::ifstream in(path, std::ios::binary);
    return {std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>()};
}
// Until it is so, for up to 10 s: a busy computer takes its time.
template <class F> bool until(F so) {
    for (int i = 0; i < 100 && !so(); ++i) std::this_thread::sleep_for(std::chrono::milliseconds(100));
    return so();
}
std::vector<std::uint8_t> bytes(const std::string& s) { return {s.begin(), s.end()}; }
}  // namespace

#ifndef _WIN32
// Stands before the system's for the code under test: for this one file it fails once, just as another program writes the file.
static std::string g_race;
extern "C" int rename(const char* from, const char* to)
#ifdef __GLIBC__
    noexcept
#endif
{
    if (!g_race.empty() && g_race == to) {
        g_race.clear();
        std::ofstream(to, std::ios::binary) << "theirs\n";
        errno = EACCES;
        return -1;
    }
    return renameat(AT_FDCWD, from, AT_FDCWD, to);
}
#endif

int main(int argc, char** argv) {
    const std::string big(40 << 20, 'x');
    if (argc == 3) {                                                  // settings that fail for longer than they are tried
        gba::write_settings_later(argv[1], "Volume=1\n");
        gba::wait_for_files();
        std::this_thread::sleep_for(std::chrono::milliseconds(12500));
        if (gba::waiting_text(argv[1]) != "Volume=1\n") return 1;
        fs::remove_all(argv[1]);
        return 0;
    }
    if (argc == 2) {
        gba::write_file_later(argv[1], bytes(big));
        return 0;
    }
    const fs::path root = fs::temp_directory_path() / ("gsr-file-writer-test-" + std::to_string(std::random_device{}()));
    fs::create_directories(root);

    gba::write_file_later(root / "big", bytes(big));                 // keeps the thread busy for a while
    std::vector<gba::FileWriteRef> saves;
    for (int i = 0; i < 50; ++i) saves.push_back(gba::write_file_later(root / "save", bytes(std::to_string(i))));
    for (int i = 0; i < 1000; ++i) gba::write_settings_later(root / "config.ini", "Volume=" + std::to_string(i) + "\n");
    const auto waiting = gba::waiting_text(root / "config.ini");
    // Had giving a file waited for the disk, all of them would be on it by now.
    check(!saves.back()->done, "giving files to the thread waits for the disk (or the big file is written too fast to show anything)");
    check(waiting && *waiting == "Volume=999\n", "the newest settings cannot be read while they wait");
    gba::wait_for_files();
    bool all = true;
    for (const auto& save : saves) all &= save->done && save->ok;
    check(all, "a save given earlier is not done after waiting");
    check(read(root / "save") == "49", "the saves are out of order");
    check(read(root / "config.ini") == "Volume=999\n", "the settings on the disk are not the newest");
    check(!gba::waiting_text(root / "config.ini"), "written settings still count as waiting");
    check(read(root / "big") == big, "the big file is not whole");

    std::ofstream(root / "no folder") << "";
    const auto refused = gba::write_file_later(root / "no folder" / "save", bytes("x"));
    const auto after = gba::write_file_later(root / "after", bytes("y"));
    gba::wait_for_files();
    check(refused->done && !refused->ok && !refused->error.empty(), "a failure is not told");
    check(after->ok && read(root / "after") == "y", "after a failure nothing more is written");

    // Settings that cannot be written for a moment: a folder is in the way. Read back as waiting, written once it is gone.
    const fs::path way = root / "blocked.ini";
    fs::create_directories(way / "full");
    gba::write_settings_later(way, "Volume=1\n");
    gba::wait_for_files();
    check(gba::waiting_text(way) == "Volume=1\n", "the next change would not start from settings that failed");
    fs::remove_all(way);
    until([&] { return !gba::waiting_text(way); });
    check(fs::is_regular_file(way) && read(way) == "Volume=1\n", "settings that failed are not tried again");
    check(!fs::exists(root / "blocked.ini.tmp"), "the recovery copy stays after the file is written");

    // A newer version makes the failed one void, and a caller can give it up.
    const fs::path next = root / "next.ini";
    fs::create_directories(next / "full");
    gba::write_settings_later(next, "old\n");
    gba::wait_for_files();
    fs::remove_all(next);
    gba::write_settings_later(next, "new\n");
    check(gba::settings_arrived(next), "settings that arrived are called failed");
    std::this_thread::sleep_for(std::chrono::milliseconds(1300));
    check(read(next) == "new\n", "settings that failed earlier replace newer ones");
    fs::remove(next);
    fs::create_directories(next / "full");
    gba::write_settings_later(next, "given up\n");
    check(!gba::settings_arrived(next), "a failure is called arrived");
    fs::remove_all(next);
    std::this_thread::sleep_for(std::chrono::milliseconds(1300));
    check(!fs::exists(next), "settings that were given up are written all the same");

    // On a drive that is not connected, and then is: the settings on it stay.
    const fs::path drive = root / "drive";
    std::ofstream(drive) << "";
    gba::write_settings_later(drive / "keys.ini", "defaults\n");
    gba::wait_for_files();
    fs::create_directories(root / "real drive");
    std::ofstream(root / "real drive" / "keys.ini", std::ios::binary) << "the player's\n";
    fs::remove(drive);
    fs::rename(root / "real drive", drive);
    check(!gba::waiting_text(drive / "keys.ini"), "the next change would not start from what the drive holds");
    std::this_thread::sleep_for(std::chrono::milliseconds(1300));
    check(read(drive / "keys.ini") == "the player's\n", "settings that failed replace those on a drive that is back");

#ifndef _WIN32
    if (geteuid() != 0) {
        // A new change that starts from what somebody else wrote meanwhile, and fails too for a moment, is not lost.
        const fs::path locked = root / "locked";
        fs::create_directories(locked);
        const auto writable = [&](bool on) { fs::permissions(locked, on ? fs::perms::owner_all : fs::perms::owner_read | fs::perms::owner_exec); };
        std::ofstream(locked / "a.ini", std::ios::binary) << "first\n";
        writable(false);
        gba::write_settings_later(locked / "a.ini", "first, mine\n");
        gba::wait_for_files();
        std::ofstream(locked / "a.ini", std::ios::binary) << "theirs\n";
        gba::write_settings_later(locked / "a.ini", "theirs, mine\n");
        gba::wait_for_files();
        writable(true);
        check(until([&] { return read(locked / "a.ini") == "theirs, mine\n"; }), "a new change is dropped because of what failed before it");
    }

    // Another program writes the file at the moment ours fails: its text stays, and ours does not count as arrived.
    const fs::path race = root / "race.ini";
    std::ofstream(race, std::ios::binary) << "first\n";
    g_race = race.string();
    gba::write_settings_later(race, "first, mine\n");
    gba::wait_for_files();
    check(g_race.empty() && read(race) == "theirs\n", "the test's own failure did not happen");
    std::this_thread::sleep_for(std::chrono::milliseconds(2500));
    check(read(race) == "theirs\n", "settings that failed replace what another program wrote at that moment");
    check(!gba::settings_arrived(race), "settings that were dropped are called arrived");
    gba::write_settings_later(race, "theirs, mine\n");
    check(gba::settings_arrived(race) && read(race) == "theirs, mine\n", "after dropped settings the next ones do not arrive");
#endif

    // A program that ends right after giving a file: this one once more.
    std::string again = "\"" + std::string(argv[0]) + "\" \"" + (root / "last").string() + "\"";
#ifdef _WIN32
    again = "\"" + again + "\"";  // cmd takes the outer ones away
#endif
    check(std::system(again.c_str()) == 0, "it does not end well");
    check(read(root / "last") == big, "the program ended before the last file was written");
    const fs::path late = root / "late.ini";
    fs::create_directories(late / "full");
    again = "\"" + std::string(argv[0]) + "\" \"" + late.string() + "\" long";
#ifdef _WIN32
    again = "\"" + again + "\"";
#endif
    check(std::system(again.c_str()) == 0, "settings that failed for long are forgotten");
    check(fs::is_regular_file(late) && read(late) == "Volume=1\n", "settings that failed for long are not tried at the end");
    fs::remove_all(root);
    if (!g_failed) std::puts("Writing beside the game: ok");
    return g_failed != 0;
}
