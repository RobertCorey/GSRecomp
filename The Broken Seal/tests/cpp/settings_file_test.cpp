// The launcher's settings files: what was chosen is there again, lines of others are kept, and when nothing can be written, as on a
// full disk, the old file stays whole. No ROM.
#include "../../../launcher/collection_preferences.h"
#include "../../../launcher/collection_settings.h"
#include "../../../launcher/collection_view_settings.h"
#include "../../../launcher/music_mod_settings.h"

#include <cstdio>
#include <functional>
#include <iterator>
#include <random>
#ifndef _WIN32
#include <csignal>
#include <sys/resource.h>
#include <unistd.h>
#endif

namespace {

namespace fs = std::filesystem;
namespace gc = gsr_collection;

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

struct Case {
    const char* what;
    fs::path file;
    std::string before;                 // lines that are not this setting's own
    std::function<bool()> save, right;  // writes it; what is read afterwards is what was written
};

void run(const fs::path& root) {
    gsr_session::LauncherAudioSettings launcher;
    launcher.gs_save_import = false;
    launcher.any_rom = launcher.gpu_field = launcher.all_cores_build = true;
    launcher.language = "de";
    gc::CollectionSettings reports{};
    reports[1].detailed_reports = false;
    reports[0].english_save_test = true;
    gc::ViewSettings view;
    view.mode = 2;
    view.aspect = 1;
    view.sharp_pixels = false;
    const fs::path game = root / "game";
    const Case cases[] = {
        {"the launcher's own", root / "local" / "launcher-settings.ini", "[Other]\nKept=1\n",
         [&] { return gsr_session::save_launcher_audio_settings(root, launcher); },
         [&] {
             const auto s = gsr_session::load_launcher_audio_settings(root);
             return !s.gs_save_import && s.any_rom && s.gpu_field && s.all_cores_build && s.language == "de";
         }},
        {"the reports", root / "local" / "collection-launcher.ini", "",
         [&] { return gc::save_settings(root, reports); },
         [&] {
             const auto s = gc::load_settings(root);
             return s[0].english_save_test && !s[1].english_save_test && s[0].detailed_reports && !s[1].detailed_reports;
         }},
        {"the view", game / "config.ini", "[KeyMap]\nPause=Shift+P\n",
         [&] { return gc::save_view_settings(game, view); },
         [&] {
             const auto s = gc::load_view_settings(game);
             return s.mode == 2 && s.aspect == 1 && !s.sharp_pixels;
         }},
        {"the music mod", game / "game_options.ini", "Autosave=1\n",
         [&] { return gc::set_music_mod(game / "game_options.ini", false); },
         [&] { return gc::music_mod_choice(game / "game_options.ini") == false; }},
    };
    for (const Case& c : cases) {
        const std::string what = c.what;
        check(c.save() && c.right(), what + ": not there again, in a new folder");
        std::ofstream(c.file, std::ios::binary | std::ios::trunc) << c.before;
        const fs::path folder = c.file.parent_path(), away = root / "away";
        fs::rename(folder, away);                               // a file stands where its folder was: nothing can be written
        std::ofstream(folder) << "";
        check(!c.save(), what + ", blocked: it says that it is saved");
        fs::remove(folder);
        fs::rename(away, folder);
        check(read(c.file) == c.before, what + ", blocked: the old file now says '" + read(c.file) + "'");
#ifndef _WIN32
        if (!c.before.empty() && geteuid() != 0) {              // there, but not to be read: what it says must not be lost
            fs::permissions(c.file, fs::perms::none);
            const bool said = !c.save();
            fs::permissions(c.file, fs::perms::owner_read | fs::perms::owner_write);
            check(said && read(c.file) == c.before, what + ", unreadable: the old file now says '" + read(c.file) + "'");
        }
        std::signal(SIGXFSZ, SIG_IGN);
        rlimit was{};
        getrlimit(RLIMIT_FSIZE, &was);
        const rlimit full{5, was.rlim_max};
        setrlimit(RLIMIT_FSIZE, &full);                         // no file grows beyond 5 bytes, as when the disk is full
        const bool said_full = !c.save();
        const std::string after = read(c.file);
        setrlimit(RLIMIT_FSIZE, &was);
        check(said_full, what + ", full disk: it says that it is saved");
        check(after == c.before, what + ", full disk: the old file now says '" + after + "'");
        for (const auto& entry : fs::directory_iterator(folder))
            check(entry.path().extension() != ".tmp", what + ", full disk: half a file is left behind");
#endif
        check(c.save() && c.right(), what + ": not there again");
        check(read(c.file).find(c.before) != std::string::npos, what + ": other lines are lost: " + read(c.file));
    }
}

}  // namespace

int main() {
    const fs::path root = fs::temp_directory_path() / ("gsr-settings-file-test-" + std::to_string(std::random_device{}()));
    try { run(root); } catch (const std::exception& e) { check(false, e.what()); }
    std::error_code ignored;
    fs::remove_all(root, ignored);
    if (!g_failed) std::puts("The launcher's settings: ok");
    return g_failed != 0;
}
