
#include "file_replace.h"

#include <atomic>
#include <cerrno>
#include <cstdio>
#include <mutex>
#include <set>
#include <system_error>

#ifdef _WIN32
#  define WIN32_LEAN_AND_MEAN
#  include <windows.h>
#  include <io.h>
#  include <process.h>
#else
#  include <fcntl.h>
#  include <unistd.h>
#endif

namespace gba {

namespace fs = std::filesystem;

// The recovery copies this program made. Once the file itself is written they
// are out of date; one from an earlier run may hold the only newer version.
namespace {
struct Copies {
    std::mutex mutex;
    std::set<fs::path> made;
    void keep(const fs::path& copy) {
        std::lock_guard lock(mutex);
        made.insert(copy);
    }
    void drop(const fs::path& copy) {
        std::lock_guard lock(mutex);
        std::error_code ec;
        if (made.erase(copy)) fs::remove(copy, ec);
    }
};
Copies& copies = *new Copies;  // never destroyed: files are written while the program ends
}  // namespace

bool replace_file(const fs::path& name, const void* data, std::size_t len,
                  std::string* err) {
    std::error_code ec;
    // A link stays one: what it leads to is replaced. A folder missing there,
    // on a drive that is not connected for example, is not made up here.
    fs::path path = name;
    bool link = false;
    for (int i = 0; i < 40 && fs::is_symlink(path, ec); ++i) {
        fs::path target = fs::read_symlink(path, ec);
        if (ec) break;
        path = target.is_absolute() ? std::move(target) : path.parent_path() / target;
        link = true;
    }
    if (!link && path.has_parent_path()) {
        fs::create_directories(path.parent_path(), ec);
        if (ec) {
            if (err) *err = "could not create directory " +
                            path.parent_path().string() + ": " + ec.message();
            return false;
        }
    }

    // A name of its own: two writers of one file, in one program or two, must
    // not write into each other's new copy.
    static std::atomic<unsigned> count{0};
#ifdef _WIN32
    const int process = _getpid();
#else
    const int process = static_cast<int>(getpid());
#endif
    fs::path tmp = path, kept = path;
    tmp += "." + std::to_string(process) + "-" + std::to_string(++count) + ".tmp";
    kept += ".tmp";
    {
#ifdef _WIN32
        std::FILE* f = _wfopen(tmp.c_str(), L"wb");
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
        fs::rename(tmp, kept, ec);
        const bool is_kept = !ec;
        if (!is_kept) fs::remove(tmp, ec);
        if (is_kept) copies.keep(kept);
        if (err) *err = "could not replace " + path.string() + " (" + why + ")" +
                        (is_kept ? "; the new copy is kept as " + kept.string() : std::string());
        return false;
    }
    copies.drop(kept);
    return true;
}

}  // namespace gba
