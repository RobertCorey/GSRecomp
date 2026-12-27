#pragma once

// Writes files whole (file_replace.h) on a thread of its own, so that a slow
// disk or a file another program holds does not hold up the picture and the
// sound. One file after another, in the order they were given. Whoever reads
// a file back, closes the game or lets it go to the background waits first
// (wait); a game that ends does so by itself (game_exit.h).

#include <atomic>
#include <cstdint>
#include <filesystem>
#include <memory>
#include <optional>
#include <string>
#include <vector>

namespace gba {

struct FileWrite {
    std::filesystem::path path;
    std::vector<std::uint8_t> bytes;
    bool settings = false;
    std::string error;              // to be read once it is done
    std::atomic<bool> done{false};
    bool ok = false;                // likewise
};
using FileWriteRef = std::shared_ptr<const FileWrite>;

FileWriteRef write_file_later(std::filesystem::path path, std::vector<std::uint8_t> bytes);

// A settings file: of several versions that wait, only the last is written. A
// failure goes to stderr, and for ten seconds it is tried again once a second;
// the next change, or the end of the program, tries once more. Not if somebody
// else has changed the file meanwhile. What waits, for its turn or to be tried
// again, is read with waiting_text, because the next change starts from it.
void write_settings_later(const std::filesystem::path& path, const std::string& text);
std::optional<std::string> waiting_text(const std::filesystem::path& path);

// Until everything given so far is on the disk, or has failed. Settings that
// have failed are tried again later, without holding this up.
void wait_for_files();

// Waits, and answers whether the newest settings given for this file are in it.
// If not they are given up, for a caller that tells the player and goes on
// from what the file holds.
bool settings_arrived(const std::filesystem::path& path);

}  // namespace gba
