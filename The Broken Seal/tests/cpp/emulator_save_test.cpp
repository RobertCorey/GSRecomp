// Emulator saves, as the launcher takes them (launcher/emulator_save.h): a good one comes in whole, anything else is refused and the
// save that was there stays. The saves are made here from numbers; no ROM.
//
// What the emulators write for these games' 64 KiB flash chip:
//   - mGBA, VisualBoyAdvance: the 65536 bytes of the chip.
//   - VisualBoyAdvance set to a 128 KiB chip, and RetroArch's cores that always keep one: 131072 bytes, the rest erased or zero.
//   - RetroArch's VBA cores: 139264 bytes, that chip and then 8 KiB for the other kind of save (EEPROM).
#include "../../../launcher/emulator_save.h"

#include <cstdint>
#include <cstdio>
#include <random>
#include <string>
#include <vector>

namespace {

namespace fs = std::filesystem;
namespace es = gsr_collection::emulator_save;
using Bytes = std::vector<std::uint8_t>;

int g_failed = 0;
void check(bool ok, const std::string& what) {
    if (ok) return;
    ++g_failed;
    std::fprintf(stderr, "FAIL %s\n", what.c_str());
}

void put_record(Bytes& flash, std::size_t at, std::size_t bytes, std::size_t summed, int number, unsigned generation, unsigned seed) {
    std::copy_n("CAMELOT", 7, flash.begin() + static_cast<std::ptrdiff_t>(at));
    flash[at + 7] = static_cast<std::uint8_t>(number);
    unsigned sum = 0;
    for (std::size_t i = 0; i + 0x10 < bytes; ++i) {
        seed = seed * 1103515245u + 12345u;
        const auto v = static_cast<std::uint8_t>(seed >> 16);
        flash[at + 0x10 + i] = v;
        if (i < summed) sum += v;
    }
    flash[at + 8] = static_cast<std::uint8_t>(sum);
    flash[at + 9] = static_cast<std::uint8_t>(sum >> 8);
    flash[at + 10] = static_cast<std::uint8_t>(generation);
    flash[at + 11] = static_cast<std::uint8_t>(generation >> 8);
}

// The chip with files 1 and 3 saved, and an older copy of file 1.
Bytes chip(int game) {
    Bytes b(es::kFlashBytes, 0xFF);
    if (game == 0) {
        for (int i : {0, 3, 2, 5}) put_record(b, 0x1000u * static_cast<unsigned>(i + 4), 0x1000, 0xFE8, i, 7, 100u + static_cast<unsigned>(i));
        for (int i : {0, 3}) put_record(b, 0x1000u * static_cast<unsigned>(i), 0x1000, 0xFE8, i, 6, 200u + static_cast<unsigned>(i));
    } else {
        put_record(b, 0x0000, 0x3000, 0x2FF0, 0, 7, 300);
        put_record(b, 0x3000, 0x3000, 0x2FF0, 2, 1, 301);
        put_record(b, 0xC000, 0x3000, 0x2FF0, 0, 6, 302);
    }
    return b;
}

Bytes with(Bytes b, std::size_t more, std::uint8_t value) {
    b.insert(b.end(), more, value);
    return b;
}

void write(const fs::path& path, const Bytes& b) {
    fs::create_directories(path.parent_path());
    std::ofstream(path, std::ios::binary | std::ios::trunc).write(reinterpret_cast<const char*>(b.data()), static_cast<std::streamsize>(b.size()));
}
Bytes read(const fs::path& path) {
    Bytes b;
    es::read_bytes(path, b);
    return b;
}
int files_under(const fs::path& path) {
    int n = 0;
    if (fs::exists(path))
        for (const auto& e : fs::recursive_directory_iterator(path)) n += e.is_regular_file();
    return n;
}

// As the launcher does it once the player has agreed: collection_rom.h import_emulator_save.
bool import(const fs::path& from, const gsr_collection::ManagedFiles files[2], std::string& error) {
    Bytes file, image;
    if (!es::read_bytes(from, file)) return false;
    const int game = es::flash_image(file, image, error);
    if (game < 0) return false;
    es::install(image, files[game].save, files[game]);
    return true;
}

void run(const fs::path& root) {
    for (int game : {0, 1}) {
        const std::string name = game ? "The Lost Age" : "The Broken Seal";
        const Bytes good = chip(game), mine = chip(1 - game), before = with(Bytes(es::kFlashBytes - 1, 0x5A), 1, 0);
        const auto fresh = [&](gsr_collection::ManagedFiles files[2]) {
            fs::remove_all(root);
            for (int g : {0, 1}) {
                files[g] = gsr_collection::storage_detail::named_paths(root, g ? "Second" : "First");
                write(files[g].save, before);
            }
        };
        struct Case { const char* what; Bytes file; bool taken; };
        Bytes zeros(es::kFlashBytes, 0), erased(es::kFlashBytes, 0xFF), damaged = good, rzip = good;
        for (std::size_t i = 0x20; i < damaged.size(); i += 0x1000) damaged[i] ^= 0x10;     // a bit in every sector
        std::copy_n("#RZIPv\1#", 8, rzip.begin());
        rzip.resize(9000);
        const Case cases[] = {
            {"mGBA or VisualBoyAdvance, 64 KiB", good, true},
            {"a 128 KiB chip, the rest erased", with(good, 0x10000, 0xFF), true},
            {"a 128 KiB chip, the rest zero", with(good, 0x10000, 0), true},
            {"RetroArch's VBA cores, 136 KiB", with(with(good, 0x10000, 0xFF), 0x2000, 0xFF), true},
            {"cut off in the last sector", Bytes(good.begin(), good.begin() + 0xFFFF), false},
            {"cut off at half", Bytes(good.begin(), good.begin() + 0x8000), false},
            {"cut off after three quarters", Bytes(good.begin(), good.begin() + 0xC800), false},
            {"cut off within the first sector", Bytes(good.begin(), good.begin() + 0x400), false},
            {"empty", {}, false},
            {"compressed by RetroArch", rzip, false},
            {"another game's, 64 KiB of zero", zeros, false},
            {"a new chip", erased, false},
            {"every record damaged", damaged, false},
            {"two of them in one file", [&] { Bytes b = good; b.insert(b.end(), mine.begin(), mine.end()); return b; }(), false},
        };
        for (const Case& c : cases) {
            const std::string what = name + ", " + c.what;
            gsr_collection::ManagedFiles files[2];
            fresh(files);
            const fs::path from = root / "from" / "picked.srm";
            write(from, c.file);
            std::string error;
            const bool taken = import(from, files, error);
            check(taken == c.taken, what + (c.taken ? ": is refused: " + error : ": is taken"));
            check(taken || !error.empty(), what + ": refused without a word");
            check(read(files[game].save) == (taken ? good : before), what + ": the save is " + (taken ? "not the whole chip" : "no longer what it was"));
            check(read(files[1 - game].save) == before, what + ": the other game's save changed");
            check(read(from) == c.file, what + ": the emulator's own file changed");
            const auto kept = root / "Saves" / "Imported";
            check(files_under(kept) == (taken ? 1 : 0), what + ": " + std::to_string(files_under(kept)) + " saves kept");
            for (const auto& e : fs::exists(kept) ? fs::recursive_directory_iterator(kept) : fs::recursive_directory_iterator())
                if (e.is_regular_file()) check(read(e.path()) == before, what + ": the save kept is not the old one");
        }
        // An oversized one put in the place of the save by hand, as the game starts.
        for (int found : {game, 1 - game}) {
            gsr_collection::ManagedFiles files[2];
            fresh(files);
            const Bytes big = with(chip(found), 0x12000, 0xFF);
            write(files[game].save, big);
            std::string error;
            const bool done = es::repair_oversized(files[game], files[game].save, game, error);
            check(done == (found == game), name + ", oversized: " + (done ? "the other game's save is taken" : error));
            check(read(files[game].save) == (done ? good : big), name + ", oversized: the save is not what it should be");
        }
    }
}

}  // namespace

int main() {
    const fs::path root = fs::temp_directory_path() / ("gsr-emulator-save-test-" + std::to_string(std::random_device{}()));
    try { run(root); } catch (const std::exception& e) { check(false, e.what()); }
    std::error_code ignored;
    fs::remove_all(root, ignored);
    if (!g_failed) std::puts("Emulator saves: ok");
    return g_failed != 0;
}
