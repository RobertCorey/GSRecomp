// gba::replace_file (engine/src/gba/file_replace.h), which writes every save, savestate and settings file. The program writes a file again and
// again, each time full of one letter. Killed at any moment, or with several programs and threads at it at once, the file is one letter
// throughout and of full length. On Windows also with the file held open by another program. The program starts itself: "write FILE LETTER".
#include "child_handles.h"
#include "file_replace.h"

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <random>
#include <string>
#include <thread>
#include <vector>
#ifdef _WIN32
#include <windows.h>
#else
#include <csignal>
#include <sys/wait.h>
#include <unistd.h>
#endif

namespace fs = std::filesystem;
using namespace std::chrono_literals;

namespace {

constexpr std::size_t kSize = 3 << 20;  // large enough to be killed in the middle of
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
// Empty when the file is one of the letters throughout, else what is wrong with it.
std::string wrong(const std::string& text, const std::string& letters) {
    if (text.size() != kSize) return "it has " + std::to_string(text.size()) + " bytes";
    if (letters.find(text[0]) == std::string::npos) return "it begins with another letter";
    const auto at = text.find_first_not_of(text[0]);
    return at == std::string::npos ? "" : "it is mixed from byte " + std::to_string(at);
}
bool put(const fs::path& path, char letter, std::string* error = nullptr) {
    const std::string text(kSize, letter);
    return gba::replace_file(path, text.data(), text.size(), error);
}
std::vector<fs::path> beside(const fs::path& path) {
    std::vector<fs::path> out;
    for (const auto& e : fs::directory_iterator(path.parent_path())) if (e.path() != path) out.push_back(e.path());
    return out;
}

// This program once more, writing until it is killed.
struct Writer {
#ifdef _WIN32
    PROCESS_INFORMATION process{};
    Writer(const char*, const fs::path& path, char letter) {
        wchar_t self[MAX_PATH] = {};
        GetModuleFileNameW(nullptr, self, MAX_PATH);
        std::wstring line = L"\"" + std::wstring(self) + L"\" write \"" + path.wstring() + L"\" " + wchar_t(letter);
        STARTUPINFOW start{};
        start.cb = sizeof(start);
        check(CreateProcessW(self, line.data(), nullptr, nullptr, FALSE, 0, nullptr, nullptr, &start, &process) != 0, "it cannot start itself");
    }
    void kill() {
        DWORD code = 0;
        GetExitCodeProcess(process.hProcess, &code);
        check(code == STILL_ACTIVE, "a writer ended by itself with " + std::to_string(code));
        TerminateProcess(process.hProcess, 9);
        WaitForSingleObject(process.hProcess, INFINITE);
        CloseHandle(process.hThread);
        CloseHandle(process.hProcess);
    }
#else
    pid_t process;
    Writer(const char* self, const fs::path& path, char letter) : process(fork()) {
        if (process) return;
        const char text[] = {letter, 0};
        execl(self, self, "write", path.c_str(), text, nullptr);
        _exit(127);
    }
    void kill() {
        int status = 0;
        ::kill(process, SIGKILL);
        waitpid(process, &status, 0);
        check(WIFSIGNALED(status), "a writer ended by itself with " + std::to_string(status));
    }
#endif
};

void killed(const char* self, const fs::path& path) {
    std::mt19937 chance(1);
    int halfway = 0;
    int kills = 0;
    for (; kills < 40 || (halfway == 0 && kills < 400); ++kills) {
        const char before = read(path)[0], letter = before == 'a' ? 'b' : 'a';
        Writer writer(self, path, letter);
        // Counted from its first file on: on a busy computer it starts late, and was always killed before it wrote.
        const auto begun = std::chrono::steady_clock::now();
        while (beside(path).empty() && std::chrono::steady_clock::now() - begun < 10s) std::this_thread::yield();
        if (kills % 2) std::this_thread::sleep_for(std::chrono::milliseconds(chance() % 60));  // at any moment
        else for (const auto end = std::chrono::steady_clock::now() + std::chrono::microseconds(chance() % (1u << chance() % 13)); std::chrono::steady_clock::now() < end;) {}  // in its first file, mostly early; a sleep is too long in Windows
        writer.kill();
        const std::string what = wrong(read(path), "ab");
        check(what.empty(), "killed while writing: " + what);
        for (const auto& left : beside(path)) {
            if (read(left).size() < kSize) ++halfway;
            fs::remove(left);
        }
    }
    check(halfway > 0, "no writer was killed in the middle of a file, so this showed nothing");
    std::printf("killed %d times, %d of them halfway through a file\n", kills, halfway);
}

void together(const char* self, const fs::path& path) {
    Writer one(self, path, 'c'), two(self, path, 'd');
    std::atomic<bool> stop{false};
    std::atomic<int> failures{0}, written{0};
    std::vector<std::thread> threads;
    for (char letter : {'e', 'f'}) threads.emplace_back([&, letter] { while (!stop) ++(put(path, letter) ? written : failures); });
    int seen = 0;
    for (const auto end = std::chrono::steady_clock::now() + 3s; std::chrono::steady_clock::now() < end;) {
        const std::string text = read(path);
#ifdef _WIN32
        if (text.empty()) continue;  // it could not be opened: just being replaced
#endif
        const std::string what = wrong(text, "abcdef");
        check(what.empty(), "four writers at once: " + what);
        if (!what.empty()) break;
        ++seen;
    }
    stop = true;
    for (auto& thread : threads) thread.join();
    one.kill();
    two.kill();
#ifndef _WIN32
    check(failures == 0, "four writers at once: " + std::to_string(failures) + " could not write");
#endif
    check(written > 0 && seen > 0, "four writers at once: nothing was written or read");
    std::printf("four writers at once: read whole %d times, %d refused\n", seen, failures.load());
    for (const auto& left : beside(path)) fs::remove(left);
}

// The new file cannot take the old one's place: the old one stays, and one copy of the new one, however often it is tried.
void refused(const fs::path& path) {
    const fs::path folder = path.parent_path() / "place";
    fs::create_directories(folder / "full");
    std::string error;
    for (char letter : {'x', 'y', 'z'}) check(!put(folder, letter, &error), "a folder is replaced by a file");
    fs::path kept = folder;
    kept += ".tmp";
    check(fs::is_directory(folder / "full"), "a folder in the place of the file is gone");
    check(wrong(read(kept), "z").empty() && error.find(kept.string()) != std::string::npos, "no copy of the newest is kept: " + error);
    check(beside(path).size() == 2, "more than one copy is kept");
    fs::remove(kept);
    // A copy that an earlier run left may be the only newer version: neither replaced nor removed.
    const fs::path other = path.parent_path() / "other";
    fs::path earlier = other;
    earlier += ".tmp";
    fs::create_directories(other / "full");
    std::ofstream(earlier) << "from an earlier run";
    check(!put(other, 'v', &error) && beside(path).size() == 4, "a second copy is not kept beside an earlier run's: " + error);
    fs::remove_all(other);
    check(put(other, 'w'), "a file cannot be written once nothing is in the way");
    std::string text;
    std::getline(std::ifstream(earlier) >> std::ws, text);
    check(text == "from an earlier run", "an earlier run's copy is lost");
    fs::remove(other);
    fs::remove(earlier);
    fs::remove_all(folder);
}

#ifndef _WIN32
void linked(const fs::path& path) {
    const fs::path link = path.parent_path() / "link.sav";
    fs::create_symlink(path.filename(), link);
    check(put(link, 'k') && fs::is_symlink(link), "a link does not stay a link");
    check(wrong(read(path), "k").empty(), "what a link leads to is not replaced");
    fs::remove(link);
    // On a drive that is not connected, and to a file that is not there yet.
    fs::create_symlink(path.parent_path() / "not connected" / "far.sav", link);
    check(!put(link, 'm') && fs::is_symlink(link) && !fs::exists(path.parent_path() / "not connected"),
          "a link to a folder that is not there is replaced, or the folder made up");
    check(gba::out_of_reach(link) && !gba::out_of_reach(path) && !gba::out_of_reach(path.parent_path() / "nothing"),
          "out of reach is not told from missing");
    fs::remove(link);
    // The folder itself is the link, as on Android.
    const fs::path far = path.parent_path() / "not connected";
    fs::create_directory_symlink(far, link);
    check(gba::out_of_reach(link / "far.sav") && gba::out_of_reach(link / "more" / "far.sav"), "a file in a linked folder that is not there is called missing");
    check(!put(link / "far.sav", 'm') && !fs::exists(far) && fs::is_symlink(link), "a linked folder that is not there is made up");
    fs::create_directory(far);
    check(!gba::out_of_reach(link / "far.sav") && !gba::out_of_reach(link / "more" / "far.sav"), "a file missing in a linked folder is called out of reach");
    check(put(link / "far.sav", 'm') && wrong(read(far / "far.sav"), "m").empty(), "a file in a linked folder is not written");
    fs::remove_all(far);
    fs::remove(link);
    fs::create_symlink("new.sav", link);
    check(put(link, 'n') && fs::is_symlink(link) && wrong(read(path.parent_path() / "new.sav"), "n").empty(),
          "a link to a file that is not there yet does not lead to one");
    fs::remove(link);
    fs::remove(path.parent_path() / "new.sav");
}
#endif

#ifdef _WIN32
void held_open(const fs::path& path) {
    const auto open = [&] { return CreateFileW(path.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING, 0, nullptr); };
    check(put(path, 'g'), "it cannot be written");
    HANDLE file = open();
    std::thread closes([&] { std::this_thread::sleep_for(60ms); CloseHandle(file); });
    std::string error;
    check(put(path, 'h', &error), "held open for a moment: " + error);
    closes.join();
    check(wrong(read(path), "h").empty(), "held open for a moment: the new one is not there");
    file = open();
    check(!put(path, 'i'), "held open for long: it says that it is written");
    CloseHandle(file);
    check(wrong(read(path), "h").empty(), "held open for long: the old one is not whole");
    for (const auto& left : beside(path)) fs::remove(left);
    check(put(path, 'j') && wrong(read(path), "j").empty(), "held open, then closed: it cannot be written");
}

// Another program, started with handles to take along as the compiler is, that stays for a while: this one once more, as "wait".
// `only`: it gets that handle and no other. Returns the program, to be closed.
HANDLE start_child(HANDLE only = nullptr) {
    wchar_t self[MAX_PATH] = {};
    GetModuleFileNameW(nullptr, self, MAX_PATH);
    std::wstring line = L"\"" + std::wstring(self) + L"\" wait";
    STARTUPINFOEXW start{};
    start.StartupInfo.cb = sizeof(start.StartupInfo);
    PROCESS_INFORMATION process{};
    DWORD flags = CREATE_NO_WINDOW;
    const gba::ChildHandles handles({only});
    handles.give(start, flags);
    check(CreateProcessW(self, line.data(), nullptr, nullptr, TRUE, flags, nullptr, nullptr, &start.StartupInfo, &process) != 0, "it cannot start itself");
    if (process.hThread) CloseHandle(process.hThread);
    return process.hProcess;
}

constexpr auto kChildLives = 3000ms;

// Programs started while files are written keep none of them open. A virus scanner may hold one for a moment, so a refused one now and
// then says nothing; when the programs do it, about half are refused.
void children(const fs::path& path) {
    std::atomic<int> tries{0};
    std::vector<HANDLE> started;
    std::thread starts([&] {
        for (int i = 0; i < 300 && (i < 60 || tries < 12); ++i) {
            started.push_back(start_child());
            std::this_thread::sleep_for(15ms);
        }
        tries = -1;
    });
    int written = 0, refused = 0;
    std::string error, first;
    while (tries >= 0) {
        if (put(path, 'p', &error)) ++written;
        else if (!refused++) first = error;
        for (int n = tries; n >= 0 && !tries.compare_exchange_weak(n, n + 1);) {}
    }
    starts.join();
    std::printf("while %zu programs started: written %d times, refused %d times\n", started.size(), written, refused);
    check(written > 0 && refused * 4 <= written + refused, "written while other programs start: " + std::to_string(refused) + " of " +
          std::to_string(written + refused) + " refused, first: " + first);

    // A file opened in the usual way, which a child does take along: only the named handle goes with ChildHandles.
    const fs::path open = path.parent_path() / "open", moved = path.parent_path() / "moved";
    const auto can_move = [&](HANDLE only) {
        std::FILE* f = _wfopen(open.c_str(), L"wb");
        started.push_back(start_child(only));
        std::fclose(f);
        std::error_code ec;
        const auto end = std::chrono::steady_clock::now() + 1s;
        for (fs::rename(open, moved, ec); ec && std::chrono::steady_clock::now() < end; fs::rename(open, moved, ec)) std::this_thread::sleep_for(20ms);
        return !ec;
    };
    SECURITY_ATTRIBUTES sa{sizeof(sa), nullptr, TRUE};
    HANDLE nothing = CreateFileW(L"NUL", GENERIC_READ, FILE_SHARE_READ, &sa, OPEN_EXISTING, 0, nullptr);
    check(can_move(nothing), "a program started with one named handle keeps another file open");
    check(!can_move(nullptr), "a program started without naming any keeps no file open, so this showed nothing");
    CloseHandle(nothing);
    for (const HANDLE process : started) {  // nothing is left behind
        WaitForSingleObject(process, 20000);
        CloseHandle(process);
    }
}
#endif

}  // namespace

#ifdef _WIN32
int wmain(int argc, wchar_t** argv) {
#else
int main(int argc, char** argv) {
#endif
#ifdef _WIN32
    if (argc == 2) {
        std::this_thread::sleep_for(kChildLives);
        return 0;
    }
#endif
    if (argc == 4) {
        const fs::path path = argv[2];
        const std::string text(kSize, static_cast<char>(argv[3][0]));
        for (;;) gba::replace_file(path, text.data(), text.size(), nullptr);
    }
    const fs::path root = fs::temp_directory_path() / ("gsr-file-replace-test-" + std::to_string(std::random_device{}())), path = root / "file.sav";
#ifdef _WIN32
    const char* self = "";
#else
    const char* self = argv[0];
#endif
    try {
        check(put(path, 'a') && beside(path).empty(), "it cannot be written, or leaves something behind");
        killed(self, path);
        together(self, path);
        refused(path);
#ifdef _WIN32
        held_open(path);
        children(path);
#else
        linked(path);
#endif
    } catch (const std::exception& e) { check(false, e.what()); }
    std::error_code ignored;
    fs::remove_all(root, ignored);
    if (!g_failed) std::puts("Replacing a file: ok");
    return g_failed != 0;
}
