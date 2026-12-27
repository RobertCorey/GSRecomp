
#include "file_replace.h"

#include <cerrno>
#include <cstdio>
#include <system_error>

#ifdef _WIN32
#  define WIN32_LEAN_AND_MEAN
#  include <windows.h>
#  include <io.h>
#else
#  include <unistd.h>
#endif

namespace gba {

namespace fs = std::filesystem;

bool replace_file(const fs::path& path, const void* data, std::size_t len,
                  std::string* err) {
    std::error_code ec;
    if (path.has_parent_path()) {
        fs::create_directories(path.parent_path(), ec);
        if (ec) {
            if (err) *err = "could not create directory " +
                            path.parent_path().string() + ": " + ec.message();
            return false;
        }
    }

    fs::path tmp = path;
    tmp += ".tmp";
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
        // The previous file is untouched; keep the complete new copy too.
        if (err) *err = "could not replace " + path.string() + " (" + why +
                        "); the new copy is kept as " + tmp.string();
        return false;
    }
    return true;
}

}  // namespace gba
