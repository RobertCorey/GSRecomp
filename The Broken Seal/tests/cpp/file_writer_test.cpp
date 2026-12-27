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
std::vector<std::uint8_t> bytes(const std::string& s) { return {s.begin(), s.end()}; }
double ms(std::chrono::steady_clock::time_point since) {
    return std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - since).count();
}
}  // namespace

int main(int argc, char** argv) {
    const std::string big(40 << 20, 'x');
    if (argc == 2) {
        gba::write_file_later(argv[1], bytes(big));
        return 0;
    }
    const fs::path root = fs::temp_directory_path() / ("gsr-file-writer-test-" + std::to_string(std::random_device{}()));
    fs::create_directories(root);

    gba::write_file_later(root / "big", bytes(big));                 // keeps the thread busy for a while
    auto began = std::chrono::steady_clock::now();
    std::vector<gba::FileWriteRef> saves;
    for (int i = 0; i < 50; ++i) saves.push_back(gba::write_file_later(root / "save", bytes(std::to_string(i))));
    for (int i = 0; i < 1000; ++i) gba::write_settings_later(root / "config.ini", "Volume=" + std::to_string(i) + "\n");
    const double took = ms(began);
    const auto waiting = gba::waiting_text(root / "config.ini");
    check(!saves.back()->done, "the big file is written too fast to show anything");
    check(took < 50, "giving files to the thread waits for the disk");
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
    for (int i = 0; i < 40 && gba::waiting_text(way); ++i) std::this_thread::sleep_for(std::chrono::milliseconds(100));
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

    // A program that ends right after giving a file: this one once more.
    std::string again = "\"" + std::string(argv[0]) + "\" \"" + (root / "last").string() + "\"";
#ifdef _WIN32
    again = "\"" + again + "\"";  // cmd takes the outer ones away
#endif
    check(std::system(again.c_str()) == 0, "it does not end well");
    check(read(root / "last") == big, "the program ended before the last file was written");
    fs::remove_all(root);
    if (!g_failed) std::puts("Writing beside the game: ok");
    return g_failed != 0;
}
