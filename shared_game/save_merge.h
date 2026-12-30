// What goes to the save files, for both games.
//
// A savestate brings back the whole save memory the game sees, with every file
// as it was then, and the files on disk may be newer. So the disk takes from
// the game only the files it saves, copies or erases; every other file stays
// as the disk has it. Only a disk without any file takes all of them with the
// first one (save_keeper.h): the save files were gone, or never there.
//
// A file is told by its records (save_record.h). A record's number says which
// file it belongs to; its place in the flash does not, as the games write each
// save into a free place, then blank the old one, and look for the newest
// record of a number before each use. A file is taken only when all of it is
// there and its parts belong to the same save, so a crash or a savestate in the
// middle of a save leaves the old file. No engine dependencies.
#pragma once
#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <vector>
#include "save_files.h"
#include "save_record.h"

namespace gsr::save_files {

struct RecordLayout {
    std::size_t bytes;    // a record with its header: a sector, or a group of them
    std::size_t summed;   // payload bytes its checksum covers
    int halves;           // records of one file: number f, then f + 3
    std::size_t stamp;    // a word of the first record ...
    std::size_t stamp_2;  // ... that the last record repeats, counted from the last record's start
};
// The Broken Seal: two sectors a file. The Lost Age: one group of three. The
// words are the ones each game's file list compares before it offers a file.
// Other numbers below 16 (The Lost Age has a record 3) are no files: each goes
// to disk by itself. 16 marks a free place.
constexpr int kNumbers = 0x10;
inline constexpr RecordLayout kBrokenSealRecords{0x1000, 0xFE8, 2, 0x20, 0x110};
inline constexpr RecordLayout kLostAgeRecords{0x3000, 0x2FF0, 1, 0x20, 0x1010};

using Bytes = std::vector<std::uint8_t>;
using FileRecords = std::array<const std::uint8_t*, 2>;  // null: not there

// The record the games' own scan of the flash settles on: the newest whose sum
// is right, the first of equals.
inline const std::uint8_t* flash_record(const RecordLayout& l, const Bytes& flash, int number) {
    const std::uint8_t* newest = nullptr;
    int best = -1;
    for (std::size_t at = 0; at + l.bytes <= flash.size(); at += l.bytes) {
        const std::uint8_t* r = flash.data() + at;
        if (!present(r) || r[7] != number || !valid(r, l.summed)) continue;
        const int generation = r[0xA] | (r[0xB] << 8);
        if (generation > best) {
            best = generation;
            newest = r;
        }
    }
    return newest;
}
inline bool same_records(const RecordLayout& l, const FileRecords& a, const FileRecords& b) {
    for (int h = 0; h < l.halves; ++h) {
        if (!a[h] != !b[h]) return false;
        if (a[h] && std::memcmp(a[h], b[h], l.bytes) != 0) return false;
    }
    return true;
}
inline bool no_records(const FileRecords& f) { return !f[0] && !f[1]; }
inline bool all_records(const RecordLayout& l, const FileRecords& f) {
    return f[0] && f[l.halves - 1];
}
inline bool one_save(const RecordLayout& l, const FileRecords& f) {
    return std::memcmp(f[0] + l.stamp, f[l.halves - 1] + l.stamp_2, 4) == 0;
}

// Makes `file` in the flash image `to` what it is in `now`.
inline void put_file(const RecordLayout& l, Bytes& to, const Bytes& now, int file, const FileRecords& records) {
    const int halves = file < kRows ? l.halves : 1;
    for (int h = 0; h < halves; ++h) {
        const int number = file + kRows * h;
        for (std::size_t at = 0; at + l.bytes <= to.size(); at += l.bytes)
            if (present(to.data() + at) && to[at + 7] == number)
                std::fill_n(to.begin() + static_cast<std::ptrdiff_t>(at), l.bytes, std::uint8_t{0xFF});
    }
    for (int h = 0; h < halves; ++h) {
        if (!records[h]) continue;
        // The game's own place if no other file is there, else the first free
        // one: both games keep one more place than they have records.
        const auto taken = [&](std::size_t at) {
            const std::uint8_t* r = to.data() + at;
            return present(r) && r[7] < kNumbers && flash_record(l, to, r[7]) == r;
        };
        std::size_t place = static_cast<std::size_t>(records[h] - now.data());
        for (std::size_t at = 0; taken(place) && at + l.bytes <= to.size(); at += l.bytes)
            if (!taken(at)) place = at;
        std::copy_n(records[h], l.bytes, to.begin() + static_cast<std::ptrdiff_t>(place));
    }
}

// Whether a record of files 1 to 3 is there, be it a damaged or a half one.
inline bool holds_records(const RecordLayout& l, const Bytes& flash) {
    for (std::size_t at = 0; at + l.bytes <= flash.size(); at += l.bytes)
        if (present(&flash[at]) && flash[at + 7] < kRows * l.halves) return true;
    return false;
}

// Files 1 to 3, in the cartridge's flash (save_keeper.h MergeSaves).
inline bool merge_flash(const RecordLayout& l, Bytes& disk, Bytes& seen, const Bytes& now, bool settled) {
    if (disk.size() != now.size() || seen.size() != now.size()) return false;
    const auto any_file = [&](const Bytes& flash) {
        for (std::size_t at = 0; at + l.bytes <= flash.size(); at += l.bytes)
            if (valid(flash.data() + at, l.summed)) return true;
        return false;
    };
    // The disk holds no save that this could lose, and what the game has is
    // none we know: better on disk as it is than dropped. The start of a first
    // save looks the same, so records with a file's number have to be at rest.
    if (now != seen && !any_file(disk) && !any_file(now)) {
        if (!settled && holds_records(l, now)) return true;
        disk = seen = now;
        return false;
    }
    bool waiting = false;
    for (int file = 0; file < kNumbers; ++file) {
        if (file >= kRows && file < kRows * l.halves) continue;  // a file's second half
        FileRecords was{}, is{};
        for (int h = 0; h < (file < kRows ? l.halves : 1); ++h) {
            was[h] = flash_record(l, seen, file + kRows * h);
            is[h] = flash_record(l, now, file + kRows * h);
        }
        if (same_records(l, was, is)) continue;
        if (file < kRows && !no_records(is)) {
            if (!all_records(l, is)) continue;
            if (!one_save(l, is) && !settled) {
                waiting = true;
                continue;
            }
        }
        put_file(l, disk, now, file, is);
        put_file(l, seen, now, file, is);
    }
    return waiting;
}

// Files 4 to 9, each at its own place in the battery extension.
inline bool merge_extension(const RecordLayout& l, Bytes& disk, Bytes& seen, const Bytes& now, bool settled) {
    if (disk.size() != now.size() || seen.size() != now.size()) return false;
    const std::size_t file_bytes = l.bytes * static_cast<std::size_t>(l.halves);
    const auto records = [&](const Bytes& from, std::size_t at) {
        FileRecords f{};
        for (int h = 0; h < l.halves; ++h) {
            const std::uint8_t* r = from.data() + at + l.bytes * static_cast<std::size_t>(h);
            if (valid(r, l.summed)) f[h] = r;
        }
        return f;
    };
    bool waiting = false, any = false;
    for (std::size_t at = kHeaderBytes; at + file_bytes <= now.size(); at += file_bytes) {
        const FileRecords is = records(now, at);
        if (same_records(l, records(seen, at), is)) continue;
        if (!no_records(is)) {
            if (!all_records(l, is)) continue;
            if (!one_save(l, is) && !settled) {
                waiting = true;
                continue;
            }
        }
        for (Bytes* to : {&disk, &seen})
            std::copy_n(now.begin() + static_cast<std::ptrdiff_t>(at), file_bytes, to->begin() + static_cast<std::ptrdiff_t>(at));
        any = true;
    }
    // Which files the list shows goes along with a save, but is none itself.
    // The Lost Age's import wants this header, so an older savestate without
    // one does not take it away.
    if (any && header_valid(now.data())) std::copy_n(now.begin(), kHeaderBytes, disk.begin());
    return waiting;
}

// RunOptions::merge_saves for a game with these records.
template <const RecordLayout& L, class Image>
bool merge_saves(Image& disk, Image& seen, const Image& now, bool settled) {
    const bool cartridge = merge_flash(L, disk.cartridge, seen.cartridge, now.cartridge, settled);
    const bool extension = merge_extension(L, disk.extension, seen.extension, now.extension, settled);
    return cartridge || extension;
}

// RunOptions::holds_saves: whether a file was ever put there and not erased. A
// damaged one counts, as something may still be got out of it.
template <const RecordLayout& L, class Image>
bool holds_saves(const Image& files) {
    if (holds_records(L, files.cartridge)) return true;
    const Bytes& more = files.extension;
    for (std::size_t at = kHeaderBytes; at + L.bytes <= more.size(); at += L.bytes)
        if (present(&more[at])) return true;
    return false;
}

}  // namespace gsr::save_files
