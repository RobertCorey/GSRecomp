// file_replace.h: replace a file's contents without ever losing the old
// copy. Shared by the battery-save flush and save-state slots.

#pragma once

#include <cstddef>
#include <filesystem>
#include <string>

namespace gba {

// Write `len` bytes to `path` through a sibling "<path>.<process>-<n>.tmp": the
// temp file is written, put on the disk and closed (every step checked), then
// renamed over `path` in one step. The destination is never deleted or
// written in place, so on any failure it keeps its previous contents.
// A temp file that failed to write is removed; a complete one whose rename
// failed is kept as "<path>.tmp", a recovery copy, and named in `err`; the next
// write that succeeds removes it, but never one from an earlier run. Creates
// the parent directory if needed. Several programs and threads may write one
// file at once: one of them comes last, and no reader sees a mixture. A link
// stays one: the file it leads to is replaced. On Android it refuses when
// almost no space is free.
bool replace_file(const std::filesystem::path& path, const void* data,
                  std::size_t len, std::string* err);

// A link into a folder that is not there, such as a drive that is not
// connected, or a file in such a folder: on Android the whole Saves folder is a
// link. The file is out of reach, which is not the same as missing: starting
// anew would replace it once the drive is back.
bool out_of_reach(const std::filesystem::path& path);

}  // namespace gba
