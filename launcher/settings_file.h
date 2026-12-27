#pragma once
#include <filesystem>
#include <string>
#include <vector>

#include "../engine/src/gba/file_replace.h"

namespace gsr_collection {
// Writes a whole settings file, making its folder. When it cannot be written,
// as on a full disk, the old file stays as it is.
inline bool write_settings_file(const std::filesystem::path& path, const std::vector<std::string>& lines) {
    std::string text;
    for (const auto& line : lines) text += line + '\n';
    return gba::replace_file(path, text.data(), text.size(), nullptr);
}
} // namespace gsr_collection
