
#include "file_replace.h"

#include <atomic>
#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <map>
#include <mutex>
#include <system_error>

#ifdef _WIN32
#  define WIN32_LEAN_AND_MEAN
#  include <windows.h>
#  include <fcntl.h>
#  include <io.h>
#  include <process.h>
#  include <sys/stat.h>
#else
#  include <fcntl.h>
#  include <unistd.h>
#endif

namespace gba {

namespace fs = std::filesystem;

// The recovery copies this program made. Once the file itself is written they
// are out of date; one from an earlier run may hold the only newer version.
namespace {
// The recovery copies this program made. Once the file itself is written they
// are out of date; one from an earlier run may hold the only newer version.
struct Copies {
    std::mutex mutex;
    std::map<fs::path, fs::path> made;  // file: its copy
    // Moves the new version there; empty when that fails.
    fs::path keep(const fs::path& file, const fs::path& tmp) {
        std::lock_guard lock(mutex);
        std::error_code ec;
        fs::path& copy = made[file];
        const bool before = !copy.empty();
        for (int i = 1; copy.empty() && i < 100; ++i) {
            fs::path name = file;
            name += i == 1 ? ".tmp" : "." + std::to_string(i) + ".tmp";
            if (!fs::exists(name, ec) && !ec) copy = name;
        }
        if (!copy.empty()) {
            fs::rename(tmp, copy, ec);
            if (!ec) return copy;
        }
        if (!before) made.erase(file);  // else it is still there, to be removed one day
        return {};
    }
    void drop(const fs::path& file) {
        std::lock_guard lock(mutex);
        std::error_code ec;
        if (const auto it = made.find(file); it != made.end()) {
            fs::remove(it->second, ec);
            made.erase(it);
        }
    }
};
#ifdef __ANDROID__
constexpr std::uintmax_t kRoomLeft = 1024 * 1024;
#endif

Copies& copies = *new Copies;  // never destroyed: files are written while the program ends

// What a link leads to, there or not; any other path as it is.
fs::path follow(fs::path path) {
    std::error_code ec;
    for (int i = 0; i < 40 && fs::is_symlink(path, ec); ++i) {
        fs::path target = fs::read_symlink(path, ec);
        if (ec) break;
        path = target.is_absolute() ? std::move(target) : path.parent_path() / target;
    }
    return path;
}
}  // namespace

bool out_of_reach(const fs::path& path) {
    std::error_code ec;
    fs::path folder = path.parent_path();
    if (fs::is_symlink(path, ec)) {
        folder = follow(path).parent_path();
        if (!folder.empty() && !fs::is_directory(folder, ec)) return true;
    }
    // The first folder above that is there, if only as a link to nowhere.
    for (; !folder.empty() && !fs::exists(folder, ec); folder = folder.parent_path()) {
        if (fs::exists(fs::symlink_status(folder, ec))) return true;
        if (folder == folder.parent_path()) break;
    }
    return false;
}

bool replace_file(const fs::path& name, const void* data, std::size_t len,
                  std::string* err) {
    std::error_code ec;
    // A link stays one: what it leads to is replaced. A folder missing there,
    // on a drive that is not connected for example, is not made up here.
    const bool link = fs::is_symlink(name, ec);
    const fs::path path = follow(name);
    if (!link && path.has_parent_path()) {
        fs::create_directories(path.parent_path(), ec);
        if (ec) {
            if (err) *err = "could not create directory " +
                            path.parent_path().string() + ": " + ec.message();
            return false;
        }
    }

#ifdef __ANDROID__
    // With a few KB left Android takes a file, fsync included, that is cut off
    // after a restart (seen with 4 to 68 KB). Only there: elsewhere a full disk
    // says so, and some network drives name no free space at all.
    const fs::path folder = path.has_parent_path() ? path.parent_path() : fs::path(".");
    // libc++ says -1, "not known", when the answer is 0.
    const std::uintmax_t told = fs::space(folder, ec).available,
                         room = told == static_cast<std::uintmax_t>(-1) ? 0 : told;
    if (!ec && room < len + kRoomLeft) {
        if (err) *err = "could not write " + path.string() + ": only " +
                        std::to_string(room / 1024) + " KB are free";
        return false;
    }
#endif

    // A name of its own: two writers of one file, in one program or two, must
    // not write into each other's new copy.
    static std::atomic<unsigned> count{0};
#ifdef _WIN32
    const int process = _getpid();
#else
    const int process = static_cast<int>(getpid());
#endif
    fs::path tmp = path;
    tmp += "." + std::to_string(process) + "-" + std::to_string(++count) + ".tmp";
    {
#ifdef _WIN32
        // Not for a program started meanwhile, such as the compiler: it would
        // keep the file open, and the rename below fails while it does.
        const int number = _wopen(tmp.c_str(), _O_WRONLY | _O_CREAT | _O_TRUNC | _O_BINARY | _O_NOINHERIT, _S_IREAD | _S_IWRITE);
        std::FILE* f = number < 0 ? nullptr : _fdopen(number, "wb");
        if (!f && number >= 0) {
            _close(number);
            fs::remove(tmp, ec);
        }
#else
        std::FILE* f = std::fopen(tmp.c_str(), "wb");
#endif
        if (!f) {
            if (err) *err = "could not open for write " + tmp.string();
            return false;
        }
        bool written = !len || std::fwrite(data, 1, len, f) == len;
        written = std::fflush(f) == 0 && written;
        // Without this a power cut after the rename can leave an empty file.
#ifdef _WIN32
        written = _commit(_fileno(f)) == 0 && written;
#elif defined(__APPLE__)
        // fsync only hands it to the drive, which may still write the rename first.
        written = (fcntl(fileno(f), F_BARRIERFSYNC) == 0 || fsync(fileno(f)) == 0 || errno == EINVAL || errno == ENOTSUP) && written;
#else
        // Some file systems cannot do it and say so with EINVAL or ENOTSUP.
        written = (fsync(fileno(f)) == 0 || errno == EINVAL || errno == ENOTSUP) && written;
#endif
        written = std::fclose(f) == 0 && written;  // a late write error shows up here
        if (!written) {
            if (err) *err = "could not write " + tmp.string();
            fs::remove(tmp, ec);
            return false;
        }
    }

#ifdef _WIN32
    // A virus scanner or a sync program may have either file open for a moment.
    DWORD error = 0;
    for (int attempt = 0; attempt < 10; ++attempt) {
        if (attempt) Sleep(20);
        error = MoveFileExW(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)
            ? 0 : GetLastError();
        if (error != ERROR_SHARING_VIOLATION && error != ERROR_ACCESS_DENIED) break;
        // These do not pass, and the game waits meanwhile.
        const DWORD kind = GetFileAttributesW(path.c_str());
        if (kind != INVALID_FILE_ATTRIBUTES && (kind & (FILE_ATTRIBUTE_READONLY | FILE_ATTRIBUTE_DIRECTORY))) break;
    }
    const bool replaced = error == 0;
    const std::string why = replaced ? std::string()
        : std::system_category().message(static_cast<int>(error));
#else
    const bool replaced = std::rename(tmp.c_str(), path.c_str()) == 0;
    const std::string why = replaced ? std::string()
        : std::generic_category().message(errno);
#endif
    if (!replaced) {
        // The previous file is untouched; keep the complete new copy too, one
        // at most: a game that cannot save tries again and again.
        const fs::path kept = copies.keep(path, tmp);
        const bool is_kept = !kept.empty();
        if (!is_kept) fs::remove(tmp, ec);
        if (err) *err = "could not replace " + path.string() + " (" + why + ")" +
                        (is_kept ? "; the new copy is kept as " + kept.string() : std::string());
        return false;
    }
    copies.drop(path);
    return true;
}

}  // namespace gba
