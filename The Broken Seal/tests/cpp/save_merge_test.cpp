// shared_game/save_merge.h and engine/src/runtime/save_keeper.h: only the files
// the game saves reach the disk, and only whole, whenever the disk is written
// and whatever savestates were loaded. Flash images are made up here, no ROM and no save.
#include <cstdio>
#include <functional>
#include <random>
#include "../../../engine/src/runtime/save_keeper.h"
#include "../../../shared_game/save_merge.h"

using namespace gsr::save_files;

namespace {

int failures = 0;
void check(bool ok, const char* game, const char* what) {
    if (ok) return;
    ++failures;
    std::printf("FAIL %s: %s\n", game, what);
}

std::vector<std::uint8_t> record(const RecordLayout& l, int number, int generation, int text,
                                 std::uint32_t stamp, bool last) {
    std::vector<std::uint8_t> r(l.bytes);
    std::minstd_rand noise(static_cast<unsigned>(text * 64 + number + 1));  // or half a record could have the right sum
    for (std::uint8_t& b : r) b = static_cast<std::uint8_t>(noise() >> 8);
    r[l.bytes / 2] = static_cast<std::uint8_t>(text);
    std::fill_n(r.begin(), kRecordHeader, std::uint8_t{0});
    if (number < kRows) std::memcpy(&r[l.stamp], &stamp, 4);
    if (last) std::memcpy(&r[l.stamp_2], &stamp, 4);
    std::memcpy(r.data(), "CAMELOT", 7);
    r[7] = static_cast<std::uint8_t>(number);
    std::uint32_t sum = 0;
    for (std::size_t i = 0; i < l.summed; ++i) sum += r[kRecordHeader + i];
    r[8] = static_cast<std::uint8_t>(sum);
    r[9] = static_cast<std::uint8_t>(sum >> 8);
    r[0xA] = static_cast<std::uint8_t>(generation);
    r[0xB] = static_cast<std::uint8_t>(generation >> 8);
    return r;
}

// The game's way: into a free place, then the old one is blanked.
struct Cartridge {
    const RecordLayout& l;
    std::mt19937& random;
    Bytes flash = Bytes(0x10000, 0xFF);
    std::function<void()> meanwhile = [] {};                // called many times within one save

    void write(int number, int text, std::uint32_t stamp, bool last) {
        const std::uint8_t* old = flash_record(l, flash, number);
        const std::size_t old_at = old ? static_cast<std::size_t>(old - flash.data()) : flash.size();
        const int generation = old ? (old[0xA] | old[0xB] << 8) + 1 : 1;
        std::vector<std::size_t> free;
        for (std::size_t at = 0; at + l.bytes <= flash.size(); at += l.bytes) {
            const std::uint8_t* r = &flash[at];
            if (!present(r) || r[7] >= 0x10 || flash_record(l, flash, r[7]) != r) free.push_back(at);
        }
        const std::size_t to = free[random() % free.size()];
        const auto r = record(l, number, generation, text, stamp, last);
        for (std::size_t sector = 0; sector < l.bytes; sector += 0x1000) {
            std::fill_n(flash.begin() + static_cast<std::ptrdiff_t>(to + sector), 0x1000, std::uint8_t{0xFF});
            meanwhile();
            for (std::size_t i = 0; i < 0x1000; ++i) {
                flash[to + sector + i] = r[sector + i];
                if (i % 0x555 == 7) meanwhile();
            }
        }
        meanwhile();
        if (old_at < flash.size()) blank(old_at);
    }
    // As the games blank a record: its sectors erased, then a header without a file.
    void blank(std::size_t at) {
        for (std::size_t sector = 0; sector < l.bytes; sector += 0x1000) {
            std::fill_n(flash.begin() + static_cast<std::ptrdiff_t>(at + sector), 0x1000, std::uint8_t{0xFF});
            meanwhile();
        }
        std::memcpy(&flash[at], "CAMELOT\x10", 8);
        std::fill_n(flash.begin() + static_cast<std::ptrdiff_t>(at) + 8, 8, std::uint8_t{0});
        meanwhile();
    }
    void save(int file, int text, std::uint32_t stamp) {
        for (int h = 0; h < l.halves; ++h) write(file + kRows * h, text, stamp, h == l.halves - 1);
    }
    void erase(int number) {
        // A savestate from the middle of a save can hold the old record too;
        // it goes first, or the file would seem to go back to it.
        const std::uint8_t* newest = flash_record(l, flash, number);
        for (std::size_t at = 0; newest && at + l.bytes <= flash.size(); at += l.bytes)
            if (&flash[at] != newest && present(&flash[at]) && flash[at + 7] == number) blank(at);
        if (newest) blank(static_cast<std::size_t>(newest - flash.data()));
    }
};
// The text of a file, 0 when there is none, -1 when it is not whole.
int text_of(const RecordLayout& l, const Bytes& flash, int file) {
    FileRecords f{};
    for (int h = 0; h < l.halves; ++h) f[h] = flash_record(l, flash, file + kRows * h);
    return no_records(f) ? 0 : all_records(l, f) && one_save(l, f) ? f[0][l.bytes / 2] : -1;
}

void merge(const RecordLayout& l, Bytes& disk, Bytes seen, const Bytes& now) {
    merge_flash(l, disk, seen, now, false);
}

void cartridge(const RecordLayout& l, const char* game) {
    std::mt19937 random(7);
    for (int round = 0; round < 300; ++round) {
        Cartridge old{l, random};
        old.save(0, 10, 100);
        if (l.halves == 1) old.write(3, 90, 0, false);
        Cartridge disk = old;                               // played on: all three files are newer or new
        for (int again = 0; again <= round % 4; ++again) disk.save(0, 20, 200);
        disk.save(1, 21, 201);
        disk.save(2, 22, 202);
        if (l.halves == 1) disk.write(3, 91, 0, false);

        Bytes out = disk.flash;
        merge(l, out, old.flash, old.flash);
        check(out == disk.flash, game, "nothing saved after the load, yet the disk changed");

        Cartridge now = old;
        now.save(1, 31, 301);
        out = disk.flash;
        merge(l, out, old.flash, now.flash);
        check(text_of(l, out, 1) == 31, game, "the file saved after the load is not on the disk");
        check(text_of(l, out, 0) == 20 && text_of(l, out, 2) == 22, game, "another file changed with it");
        if (l.halves == 1) check(flash_record(l, out, 3)[l.bytes / 2] == 91, game, "record 3 changed with it");
        now.save(1, 32, 302);
        now.save(0, 33, 303);
        out = disk.flash;
        merge(l, out, old.flash, now.flash);
        check(text_of(l, out, 1) == 32 && text_of(l, out, 0) == 33 && text_of(l, out, 2) == 22, game,
              "two files saved after the load are not both on the disk, or the third changed");
        now.erase(0);
        if (l.halves == 2) {
            out = disk.flash;
            merge(l, out, old.flash, now.flash);
            check(text_of(l, out, 0) == 20, game, "a file half erased went to the disk");
            now.erase(3);
        }
        out = disk.flash;
        merge(l, out, old.flash, now.flash);
        check(text_of(l, out, 0) == 0 && text_of(l, out, 1) == 32, game, "a file erased after the load is still there");

        if (l.halves == 2) {                                // a savestate made between the two halves of a save
            Cartridge half = old;
            half.write(0, 40, 400, false);
            out = disk.flash;
            merge(l, out, old.flash, half.flash);
            check(text_of(l, out, 0) == 20, game, "half a save went to the disk");
            now.flash = half.flash;
            now.write(3, 40, 400, true);
            out = disk.flash;
            merge(l, out, half.flash, now.flash);
            check(text_of(l, out, 0) == 40, game, "a save that the savestate held half of is not on the disk whole");
        }
        Bytes blank(0x10000, 0xFF);
        merge(l, blank, old.flash, now.flash);
        check(text_of(l, blank, 1) == text_of(l, now.flash, 1), game, "no save file yet: the save is lost");
    }
    // No savestate: the first save ever, cut short at every step.
    Cartridge first{l, random};
    const Bytes none = first.flash;
    for (int h = 0; h < l.halves; ++h) {
        Bytes out = none;
        merge(l, out, none, first.flash);
        check(out == none, game, "a save under way went to the disk");
        first.write(kRows * h, 50, 500, h == l.halves - 1);
    }
    Bytes whole = none;
    merge(l, whole, none, first.flash);
    check(whole == first.flash, game, "the first save does not get to the disk as the game wrote it");

    Bytes unknown(0x10000, 0xFF), changed = unknown, out = unknown;
    changed[5] = 1;
    merge(l, out, unknown, changed);
    check(out == changed, game, "a save of another layout is lost");
}

void extension(const RecordLayout& l, const char* game) {
    const std::size_t file_bytes = l.bytes * static_cast<std::size_t>(l.halves);
    const auto put = [&](Bytes& to, int file, int text, std::uint32_t stamp, int halves) {
        for (int h = 0; h < halves; ++h) {
            const auto r = record(l, kRows * h, 1, text, stamp, h == l.halves - 1);
            std::copy(r.begin(), r.end(), to.begin() + static_cast<std::ptrdiff_t>(
                kHeaderBytes + file_bytes * static_cast<std::size_t>(file) + l.bytes * static_cast<std::size_t>(h)));
        }
    };
    const auto text = [&](const Bytes& from, int file) {
        return int(from[kHeaderBytes + file_bytes * static_cast<std::size_t>(file) + l.bytes / 2]);
    };
    Bytes seen;
    const Bytes empty(kHeaderBytes + 6 * file_bytes, 0);
    Bytes old = empty, disk = empty;
    put(old, 0, 10, 100, l.halves);
    put(disk, 0, 20, 200, l.halves);
    put(disk, 5, 25, 205, l.halves);
    Bytes now = old, out = disk;
    set_window_base(now.data(), 3, 3);                                             // the list was scrolled
    merge_extension(l, out, seen = old, now, false);
    check(out == disk, game, "scrolling the list changed files 4 to 9");
    put(now, 5, 35, 305, l.halves);
    merge_extension(l, out, seen = old, now, false);
    check(text(out, 5) == 35 && text(out, 0) == 20 && out[5] == 3, game, "the autosave after a load took file 4 along, or is lost");
    set_window_base(disk.data(), 2, 2);
    now = old;
    put(now, 5, 36, 306, l.halves);
    std::fill_n(now.begin(), kHeaderBytes, std::uint8_t{0});
    out = disk;
    merge_extension(l, out, seen = old, now, false);
    check(header_valid(out.data()), game, "an old savestate without a header took the disk's away");
    if (l.halves == 2) {
        now = old;
        put(now, 0, 40, 400, 1);
        out = disk;
        merge_extension(l, out, seen = old, now, false);
        check(out == disk, game, "half of file 4 went to the disk");
    }
    merge_extension(l, out, seen, Bytes{}, false);
}

// Hours of play: saves, erased files, savestates, the program closed and started
// again, and the disk written at any moment, also in the middle of a save.
template <const RecordLayout& L>
void session(const char* game) {
    using gbarecomp::SaveImage;
    using gbarecomp::SaveKeeper;
    std::mt19937 random(11);
    for (int round = 0; round < 100; ++round) {
        Cartridge play{L, random};
        Bytes disk = play.flash;                            // the save file
        SaveKeeper keeper({disk, {}}, merge_saves<L>, holds_saves<L>);
        std::array<int, kRows> on_disk{}, wanted{};         // what each file held at the last look; what the game last did
        struct State { Bytes flash; };
        std::vector<State> states{{play.flash}};            // one from before the first save
        int busy = -1, text = 0;
        const auto look = [&](bool done) {
            const bool bare = !holds_saves<L>(SaveImage{disk, {}});  // then a savestate's files may all go there
            const auto step = keeper.next({play.flash, {}}, false);
            if (keeper.cartridge_changed(step)) disk = step.disk.cartridge;
            keeper.cartridge_done(step);
            for (int f = 0; f < kRows; ++f) {
                const int now = text_of(L, disk, f);
                check(now == on_disk[f] || (f == busy && now == wanted[f]) ||
                          (bare && now == text_of(L, play.flash, f)), game,
                      "a write in the middle of a save changed another file, or put an older or half a file there");
                if (now == wanted[f] || f != busy) on_disk[f] = now;
                if (done && f == busy) check(now == wanted[f], game, "a finished save is not on the disk");
            }
        };
        play.meanwhile = [&] {
            if (random() % 6 == 0) look(false);
            if (random() % 60 == 0 && states.size() < 40) states.push_back({play.flash});
        };
        for (int turn = 0; turn < 30; ++turn) {
            busy = static_cast<int>(random() % kRows);
            const bool erase = random() % 8 == 0;
            // Erasing a file the game does not see changes nothing.
            wanted[busy] = !erase ? (text = text % 200 + 1) : text_of(L, play.flash, busy) != 0 ? 0 : on_disk[busy];
            if (erase) {
                for (int h = 0; h < L.halves; ++h) play.erase(busy + kRows * h);
                look(true);
            } else {
                play.save(busy, text, static_cast<std::uint32_t>(1000 + round * 100 + turn));
                look(true);
            }
            busy = -1;
            if (random() % 3 == 0) states.push_back({play.flash});
            if (random() % 3 == 0) {                        // a savestate, perhaps from the middle of a save, left again at once
                look(false);
                play.flash = states[random() % states.size()].flash;
                keeper.state_loaded({play.flash, {}});
                look(false);
            } else if (random() % 6 == 0) {
                look(false);
                play.flash = disk;
                keeper = SaveKeeper({disk, {}}, merge_saves<L>, holds_saves<L>);
            }
        }
    }
    // Records that never look like one save's are taken once nothing moves any more.
    Cartridge odd{L, random};
    SaveKeeper keeper({odd.flash, {}}, merge_saves<L>, holds_saves<L>);
    odd.write(0, 60, 600, false);
    if (L.halves == 2) odd.write(3, 61, 601, true);
    auto step = keeper.next({odd.flash, {}}, true);
    if (L.halves == 1) return;
    check(step.waiting && !keeper.cartridge_changed(step), game, "two saves' halves went to the disk at once");
    keeper.cartridge_done(step);
    step = keeper.next({odd.flash, {}}, false);
    check(step.waiting && !keeper.cartridge_changed(step), game, "two saves' halves went to the disk after a moment");
    step = keeper.next({odd.flash, {}}, true);
    check(!step.waiting && step.disk.cartridge == odd.flash, game, "a save of unknown make never gets to the disk");
}

// A savestate with files 1, 2, 4 and 9, and nothing of them on the disk.
template <const RecordLayout& L>
void brought(const char* game) {
    using gbarecomp::SaveImage;
    using gbarecomp::SaveKeeper;
    std::mt19937 random(13);
    const std::size_t file_bytes = L.bytes * static_cast<std::size_t>(L.halves);
    const auto place = [&](int file) { return kHeaderBytes + file_bytes * static_cast<std::size_t>(file - 4); };
    const auto put = [&](Bytes& to, int file, int text) {
        for (int h = 0; h < L.halves; ++h) {
            const auto r = record(L, kRows * h, 1, text, static_cast<std::uint32_t>(text), h == L.halves - 1);
            std::copy(r.begin(), r.end(), to.begin() + static_cast<std::ptrdiff_t>(place(file) + L.bytes * static_cast<std::size_t>(h)));
        }
    };
    // Files 1, 2, 3, 4 and 9.
    const auto held = [&](const SaveImage& i) {
        const auto more = [&](int file) { return present(&i.extension[place(file)]) ? int(i.extension[place(file) + L.bytes / 2]) : 0; };
        return std::array<int, 5>{text_of(L, i.cartridge, 0), text_of(L, i.cartridge, 1), text_of(L, i.cartridge, 2), more(4), more(9)};
    };
    using Texts = std::array<int, 5>;
    const SaveImage none{Bytes(0x10000, 0xFF), Bytes(kHeaderBytes + 6 * file_bytes, 0)};
    Cartridge old{L, random};
    old.save(0, 10, 100);
    old.save(1, 11, 101);
    SaveImage state{old.flash, none.extension};
    put(state.extension, 4, 14);
    put(state.extension, 9, 19);
    // The disk as it is after this step; with `fails` only the cartridge's file could be written.
    SaveImage disk;
    const auto write = [&](SaveKeeper& keeper, const SaveImage& now, bool fails = false) {
        const auto step = keeper.next(now, false);
        if (keeper.cartridge_changed(step)) disk.cartridge = step.disk.cartridge;
        keeper.cartridge_done(step);
        if (fails) return;
        if (keeper.extension_changed(step)) disk.extension = step.disk.extension;
        keeper.extension_done(step);
    };
    const auto begin = [&](const SaveImage& files) {
        disk = files;
        SaveKeeper keeper(files, merge_saves<L>, holds_saves<L>);
        keeper.state_loaded(state);
        write(keeper, state);
        check(disk == files, game, "a savestate only loaded changed the disk");
        return keeper;
    };

    SaveKeeper keeper = begin(none);
    Cartridge play = old;
    play.meanwhile = [&] {
        write(keeper, {play.flash, state.extension});
        check(held(disk) == Texts{} || held(disk) == Texts{10, 11, 33, 14, 19}, game, "a savestate's files went to the disk before the save was whole");
    };
    play.save(2, 33, 303);
    write(keeper, {play.flash, state.extension});
    play.meanwhile = [] {};
    check(held(disk) == Texts{10, 11, 33, 14, 19}, game, "no save files: those of the savestate are lost with the next save");
    keeper.state_loaded(none);                              // from here on the disk has files, and only the saved one changes
    Cartridge fresh{L, random};
    fresh.save(0, 40, 400);
    write(keeper, {fresh.flash, none.extension});
    check(held(disk) == Texts{40, 11, 33, 14, 19}, game, "a later savestate without files changed more than the file saved");

    keeper = begin(none);                                   // the Autosave: only the extension moves
    SaveImage now = state;
    put(now.extension, 9, 29);
    write(keeper, now);
    check(held(disk) == Texts{10, 11, 0, 14, 29}, game, "no save files: those of the savestate are lost with the Autosave");

    keeper = begin(none);                                   // one of the two files cannot be written at first
    play.flash = old.flash;
    play.save(2, 33, 303);
    write(keeper, {play.flash, state.extension}, true);
    write(keeper, {play.flash, state.extension});
    check(held(disk) == Texts{10, 11, 33, 14, 19}, game, "a failed write lost the savestate's other files");

    keeper = begin(none);
    play.flash = old.flash;
    for (int h = 0; h < L.halves; ++h) play.erase(kRows * h);
    write(keeper, {play.flash, state.extension});
    check(held(disk) == Texts{0, 11, 0, 14, 19}, game, "no save files: a file erased after the load came back, or the others are lost");

    SaveImage bad = none;                                   // a damaged file may still be worth something
    put(bad.extension, 5, 25);
    bad.extension[place(5) + 0x20] ^= 1;
    check(holds_saves<L>(bad), game, "a damaged file counts as none");
    keeper = begin(bad);
    play.flash = old.flash;
    play.save(2, 33, 303);
    write(keeper, {play.flash, state.extension});
    check(held(disk) == Texts{0, 0, 33, 0, 0} && std::equal(bad.extension.begin(), bad.extension.end(), disk.extension.begin()),
          game, "a disk with a damaged file took more than the file saved");
    // The first save ever, looked at all along and left in the middle for the savestate.
    disk = none;
    SaveKeeper first(none, merge_saves<L>, holds_saves<L>);
    Cartridge begun{L, random};
    SaveImage half = none;
    begun.meanwhile = [&] {
        write(first, {begun.flash, none.extension});
        check(!holds_saves<L>(disk), game, "the beginning of the first save went to the disk");
    };
    begun.write(0, 50, 500, false);
    if (L.halves == 1) check(begun.flash != none.cartridge, game, "nothing was begun");
    if (L.halves == 2) half.cartridge = begun.flash;
    write(first, half);
    first.state_loaded(state);
    play.flash = old.flash;
    play.save(2, 33, 303);
    write(first, {play.flash, state.extension});
    check(held(disk) == Texts{10, 11, 33, 14, 19}, game, "a first save left in the middle: the savestate's files are lost");

    // Only a damaged file 1 on the disk, and a savestate without files.
    Cartridge broken{L, random};
    broken.save(0, 60, 600);
    for (std::size_t at = 0; at + L.bytes <= broken.flash.size(); at += L.bytes)
        if (present(&broken.flash[at])) broken.flash[at + 0x40] ^= 1;
    disk = {broken.flash, none.extension};
    SaveKeeper damaged(disk, merge_saves<L>, holds_saves<L>);
    damaged.state_loaded(none);
    Cartridge anew{L, random};
    anew.meanwhile = [&] {
        write(damaged, {anew.flash, none.extension});
        check(disk.cartridge == broken.flash || text_of(L, disk.cartridge, 1) == 61, game, "a damaged file was wiped by a save under way");
    };
    anew.save(1, 61, 601);

    check(!holds_saves<L>(none) && holds_saves<L>(state), game, "files told wrongly");
}

}  // namespace

int main() {
    cartridge(kBrokenSealRecords, "The Broken Seal");
    cartridge(kLostAgeRecords, "The Lost Age");
    extension(kBrokenSealRecords, "The Broken Seal");
    extension(kLostAgeRecords, "The Lost Age");
    brought<kBrokenSealRecords>("The Broken Seal");
    brought<kLostAgeRecords>("The Lost Age");
    session<kBrokenSealRecords>("The Broken Seal");
    session<kLostAgeRecords>("The Lost Age");
    if (!failures) std::puts("save_merge: all passed");
    return failures != 0;
}
