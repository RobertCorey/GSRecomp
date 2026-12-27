#pragma once
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

#include "../engine/src/gba/file_replace.h"

namespace gsr_collection {
// The file's lines; none when there is no file. False when it is there but cannot be read: writing it then would lose what it says.
inline bool read_settings_file(const std::filesystem::path& path, std::vector<std::string>& lines) {
    std::ifstream input(path);
    if (!input) {
        std::error_code error;
        return !std::filesystem::exists(path, error) && !error;
    }
    for (std::string line; std::getline(input, line);) lines.push_back(line);
    return !input.bad();
}

// Writes a whole settings file, making its folder. When it cannot be written,
// as on a full disk, the old file stays as it is.
inline bool write_settings_file(const std::filesystem::path& path, const std::vector<std::string>& lines) {
    std::string text;
    for (const auto& line : lines) text += line + '\n';
    return gba::replace_file(path, text.data(), text.size(), nullptr);
}
} // namespace gsr_collection
