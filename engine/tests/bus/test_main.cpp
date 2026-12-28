// bus_tests: ROM header parser, save chips (SRAM, EEPROM, Flash detection),
// BIOS-window and undocumented-IO writes, WAITCNT cycle tables, and the
// bus write observers.

#include <array>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <string>
#include <vector>

#include "gba_rom_header.h"
#include "gba_bus.h"
#include "gba_ppu.h"
#include "save_extension.h"
#include "../gs1_test_layout.h"
#include "gba_save.h"
#include "snapshot.h"
#include "runtime_arm.h"
#include "interpreter.h"
#include "thumb_decode.h"
#include "runtime_bus_bridge.h"

extern "C" uint8_t g_runtime_mem_cost[16][2][2];  // runtime_bus_bridge.cpp

namespace {

int failures = 0;

struct RamImageWriteEvent {
    uint32_t pc = 0;
    uint32_t addr = 0;
    uint32_t width = 0;
};
RamImageWriteEvent ram_image_write_events[8]{};
unsigned ram_image_write_event_count = 0;

void record_ram_image_write(uint64_t, uint32_t pc, uint8_t,
                            uint32_t addr, uint32_t width) {
    if (ram_image_write_event_count >= 8u) return;
    ram_image_write_events[ram_image_write_event_count++] = {pc, addr, width};
}

template <typename A, typename B>
void check_eq(const char* test, const char* tag, A got, B expect) {
    if (got != static_cast<A>(expect)) {
        std::printf("FAIL %s: %s mismatch (got 0x%llx, expected 0x%llx)\n",
                    test, tag,
                    static_cast<unsigned long long>(got),
                    static_cast<unsigned long long>(expect));
        ++failures;
    }
}

void check_str(const char* test, const char* tag,
               const std::string& got, const char* expect) {
    if (got != expect) {
        std::printf("FAIL %s: %s = \"%s\" (expected \"%s\")\n",
                    test, tag, got.c_str(), expect);
        ++failures;
    }
}

void check_bool(const char* test, const char* tag,
                bool got, bool expect) {
    if (got != expect) {
        std::printf("FAIL %s: %s = %d (expected %d)\n",
                    test, tag, got ? 1 : 0, expect ? 1 : 0);
        ++failures;
    }
}

// Build a synthetic but valid-shape ROM and verify the parser
// extracts each field correctly.
std::vector<uint8_t> build_synthetic_rom(const char* title,
                                         const char* code,
                                         const char* maker,
                                         uint8_t software_version,
                                         const char* save_signature,
                                         std::size_t total_size) {
    std::vector<uint8_t> rom(total_size, 0);

    // 0x000: B 0x080000C0  (jump to immediately after header).
    //   imm24 such that 0x080000C0 = (pc=0x08000000) + 8 + (imm24 << 2)
    //   → imm24 = (0xC0 - 8) / 4 = 0x2E.
    uint32_t branch = 0xEA00002Eu;
    rom[0x00] = branch        & 0xFF;
    rom[0x01] = (branch >> 8)  & 0xFF;
    rom[0x02] = (branch >> 16) & 0xFF;
    rom[0x03] = (branch >> 24) & 0xFF;

    // 0x004..0x09F: logo; we just fill with non-zero, non-0xFF varied
    // bytes so looks_like_logo() accepts it.
    for (int i = 0; i < 156; ++i) {
        rom[0x04 + i] = static_cast<uint8_t>((i * 17 + 3) & 0xFF);
    }

    // 0x0A0..0x0AB: title (NUL-padded).
    std::memset(rom.data() + 0xA0, 0, 12);
    std::memcpy(rom.data() + 0xA0, title,
                std::min<std::size_t>(12, std::strlen(title)));

    // 0x0AC..0x0AF: game code.
    std::memcpy(rom.data() + 0xAC, code, 4);

    // 0x0B0..0x0B1: maker.
    std::memcpy(rom.data() + 0xB0, maker, 2);

    rom[0xB2] = 0x96;   // fixed
    rom[0xB3] = 0x00;   // GBA main unit
    rom[0xB4] = 0x00;   // device type
    // 0xB5..0xBB: reserved zero.
    rom[0xBC] = software_version;

    // 0xBD: complement. Computed as -(0x19 + sum(0xA0..0xBC)) & 0xFF.
    uint32_t sum = 0x19;
    for (int off = 0xA0; off <= 0xBC; ++off) sum += rom[off];
    rom[0xBD] = static_cast<uint8_t>((-static_cast<int>(sum)) & 0xFF);

    // Drop the save signature at 0x1000 (4-byte aligned) if requested.
    if (save_signature && total_size >= 0x1100) {
        std::memcpy(rom.data() + 0x1000, save_signature,
                    std::strlen(save_signature));
    }

    return rom;
}

void test_minishcap_like() {
    auto rom = build_synthetic_rom("ZELDA MC", "AZME", "01", 0x00,
                                   "EEPROM_V124", 64 * 1024);
    auto h = gba::parse_rom(rom.data(), rom.size());
    check_bool("minishcap_like", "ok", h.ok, true);
    check_str ("minishcap_like", "title", h.game_title, "ZELDA MC");
    check_str ("minishcap_like", "code",  h.game_code,  "AZME");
    check_str ("minishcap_like", "maker", h.maker_code, "01");
    check_eq  ("minishcap_like", "fixed_b2", h.fixed_b2, 0x96);
    check_eq  ("minishcap_like", "entry_target", h.entry_target, 0x080000C0u);
    check_bool("minishcap_like", "entry_is_branch", h.entry_is_branch, true);
    check_bool("minishcap_like", "complement_valid", h.complement_valid, true);
    check_bool("minishcap_like", "logo_present", h.logo_present, true);
    check_eq  ("minishcap_like", "save_type",
               static_cast<int>(h.save_type), static_cast<int>(gba::SaveType::EEPROM));
    check_str ("minishcap_like", "save_signature", h.save_signature, "EEPROM_V");
    check_eq  ("minishcap_like", "save_signature_offset",
               h.save_signature_offset, 0x1000u);
}

void test_corrupt_header() {
    auto rom = build_synthetic_rom("X", "XXXX", "00", 0x00,
                                   nullptr, 64 * 1024);
    // Stomp the fixed 0x96 byte.
    rom[0xB2] = 0x00;
    auto h = gba::parse_rom(rom.data(), rom.size());
    check_bool("corrupt_header", "ok", h.ok, false);
}

void test_no_save_signature() {
    auto rom = build_synthetic_rom("GAME", "XXXX", "00", 0x00,
                                   nullptr, 64 * 1024);
    auto h = gba::parse_rom(rom.data(), rom.size());
    check_bool("no_save_signature", "ok", h.ok, true);
    check_eq  ("no_save_signature", "save_type",
               static_cast<int>(h.save_type),
               static_cast<int>(gba::SaveType::Unknown));
}

void test_sram_signature() {
    auto rom = build_synthetic_rom("GAME", "XXXX", "00", 0x00,
                                   "SRAM_V112", 64 * 1024);
    auto h = gba::parse_rom(rom.data(), rom.size());
    check_eq  ("sram_signature", "save_type",
               static_cast<int>(h.save_type),
               static_cast<int>(gba::SaveType::SRAM));
}

void test_sram_controller_and_snapshot() {
    gba::GbaSave save;
    save.configure_sram(32 * 1024);
    check_bool("sram_controller", "enabled", save.sram_enabled(), true);
    check_eq("sram_controller", "size", save.sram_size(),
             static_cast<std::size_t>(32 * 1024));
    check_eq("sram_controller", "blank", save.sram_read(0x1234), 0xFFu);

    save.sram_write(0x1234, 0x5A);
    check_eq("sram_controller", "written", save.sram_read(0x1234), 0x5Au);
    check_eq("sram_controller", "32k_mirror", save.sram_read(0x9234), 0x5Au);
    check_bool("sram_controller", "write_dirty", save.dirty(), true);
    save.clear_dirty();
    save.sram_write(0x9234, 0x5A);
    check_bool("sram_controller", "same_write_clean", save.dirty(), false);

    gbarecomp::debug::SnapshotWriter writer;
    save.serialize(writer);
    gba::GbaSave restored;
    gbarecomp::debug::SnapshotReader reader(writer.buffer().data(),
                                             writer.buffer().size());
    restored.deserialize(reader);
    check_bool("sram_snapshot", "reader_ok", reader.ok(), true);
    check_bool("sram_snapshot", "enabled", restored.sram_enabled(), true);
    check_eq("sram_snapshot", "size", restored.sram_size(),
             static_cast<std::size_t>(32 * 1024));
    check_eq("sram_snapshot", "byte", restored.sram_read(0x1234), 0x5Au);

    std::array<uint8_t, 3> persisted{{0x10, 0x20, 0x30}};
    check_bool("sram_persist", "load",
               restored.load_sram_bytes(persisted.data(), persisted.size()), true);
    check_eq("sram_persist", "prefix", restored.sram_read(2), 0x30u);
    check_eq("sram_persist", "fill", restored.sram_read(3), 0xFFu);
    check_bool("sram_persist", "load_clean", restored.dirty(), false);
}

// A complete SAVE section whose SRAM size disagrees with its buffer must
// fail the reader, so the loader restores the running game.
void test_sram_snapshot_rejects_size_mismatch() {
    gba::GbaSave save;
    save.configure_sram(32 * 1024);
    gbarecomp::debug::SnapshotWriter writer;
    save.serialize(writer);
    std::vector<uint8_t> blob = writer.buffer();
    // Trailing block: ... u64 sram_size_, u32 length, data.
    const std::size_t size_at = blob.size() - 32 * 1024 - 4 - 8;
    blob[size_at + 1] = 0x90;  // 0x9000 bytes, not 0x8000
    gba::GbaSave restored;
    gbarecomp::debug::SnapshotReader reader(blob.data(), blob.size());
    restored.deserialize(reader);
    check_bool("sram_snapshot_mismatch", "rejected", reader.ok(), false);
}

// A complete AUDIO section whose ring head is past the fixed ring must fail
// the reader instead of letting the next sample write out of bounds.
void test_audio_snapshot_rejects_ring_index() {
    gba::GbaBus bus;
    gbarecomp::debug::SnapshotWriter writer;
    bus.audio().serialize(writer);
    std::vector<uint8_t> blob = writer.buffer();
    {
        gbarecomp::debug::SnapshotReader reader(blob.data(), blob.size());
        bus.audio().deserialize(reader, bus.io().raw(), gba::GbaIo::kIoSize);
        check_bool("audio_snapshot", "round_trip_ok", reader.ok(), true);
    }
    // u32 ring length (16384), the ring, then u64 head.
    const uint8_t ring_len[4] = {0x00, 0x40, 0x00, 0x00};
    std::size_t at = 0;
    while (at + 4 <= blob.size() && std::memcmp(&blob[at], ring_len, 4) != 0) ++at;
    const std::size_t head_at = at + 4 + 16384 * sizeof(int16_t);
    check_bool("audio_snapshot", "layout_found", head_at + 8 <= blob.size(), true);
    if (head_at + 8 > blob.size()) return;
    std::memset(&blob[head_at], 0, 8);
    blob[head_at + 1] = 0x40;  // head = 16384, one past the ring
    gbarecomp::debug::SnapshotReader reader(blob.data(), blob.size());
    bus.audio().deserialize(reader, bus.io().raw(), gba::GbaIo::kIoSize);
    check_bool("audio_snapshot", "bad_head_rejected", reader.ok(), false);
}

// Channel 2 is stored as raw bytes after channel 1. A frequency of 2048 is a
// period of 0, on which the mixer would run forever; a flag that is neither 0
// nor 1 is no bool.
void test_audio_snapshot_rejects_channel_values() {
    gba::GbaBus bus;
    bus.audio().write_io8(0x068, 0x80, 0);  // SOUND2CNT_L: half duty
    bus.audio().write_io8(0x069, 0xF0, 0);  // full volume
    bus.audio().write_io8(0x06C, 0x55, 0);  // SOUND2CNT_H: frequency 0x755
    bus.audio().write_io8(0x06D, 0x07, 0);
    gbarecomp::debug::SnapshotWriter writer;
    bus.audio().serialize(writer);
    const std::vector<uint8_t> good = writer.buffer();
    const auto loads = [&](std::size_t at, uint8_t low, uint8_t high) {
        std::vector<uint8_t> blob = good;
        blob[at] = low;
        blob[at + 1] = high;
        gba::GbaBus other;
        gbarecomp::debug::SnapshotReader reader(blob.data(), blob.size());
        other.audio().deserialize(reader, other.io().raw(), gba::GbaIo::kIoSize);
        return reader.ok();
    };
    std::size_t at = 0;
    while (at + 2 <= good.size() && !(good[at] == 0x55 && good[at + 1] == 0x07)) ++at;
    check_bool("audio_channels", "layout_found", at + 2 <= good.size(), true);
    if (at + 2 > good.size()) return;
    check_bool("audio_channels", "highest_frequency_loads", loads(at, 0xFF, 0x07), true);
    check_bool("audio_channels", "period_0_rejected", loads(at, 0x00, 0x08), false);
    check_bool("audio_channels", "flag_rejected", loads(0, 0x80, good[1]), false);
}

void test_sram_bus_width_and_region_mirroring() {
    gba::GbaBus bus;
    bus.save().configure_sram(32 * 1024);

    bus.write16(0x0E000001u, 0xABCDu);
    check_eq("sram_bus", "write16_low_byte", bus.read8(0x0E000001u), 0xCDu);
    check_eq("sram_bus", "read16_replicates", bus.read16(0x0E000001u), 0xCDCDu);

    // The 32 KiB SRAM address lines mirror throughout the 0E/0F save region.
    bus.write32(0x0F008002u, 0x12345678u);
    check_eq("sram_bus", "region_mirror", bus.read8(0x0E000002u), 0x78u);
    check_eq("sram_bus", "read32_replicates", bus.read32(0x0E000002u),
             0x78787878u);
}

void test_bios_undocumented_io_write() {
    gba::GbaBus bus;
    check_eq("undoc_io_410", "initial_unhandled",
             bus.io().unmapped_count(), static_cast<std::size_t>(0));
    bus.write8(0x04000410u, 0xFFu);
    check_eq("undoc_io_410", "bios_write_handled",
             bus.io().unmapped_count(), static_cast<std::size_t>(0));
    // Neighboring extended-IO writes remain loud; only the observed register
    // is admitted.
    bus.write8(0x04000411u, 0xFFu);
    check_eq("undoc_io_410", "neighbor_unhandled",
             bus.io().unmapped_count(), static_cast<std::size_t>(1));
}

void test_bios_window_writes_are_ignored() {
    gba::GbaBus bus;
    check_eq("bios_write", "initial_unmapped", bus.unmapped_count(),
             static_cast<std::size_t>(0));
    bus.write8(0x00000001u, 0x12u);
    bus.write16(0x00000002u, 0x3456u);
    bus.write32(0x00000004u, 0x789ABCDEu);
    check_eq("bios_write", "ignored_without_unmapped_diagnostic",
             bus.unmapped_count(), static_cast<std::size_t>(0));
}

void test_flash1m_beats_flash() {
    // FLASH1M_V must win over the bare FLASH_V prefix detection.
    auto rom = build_synthetic_rom("GAME", "XXXX", "00", 0x00,
                                   "FLASH1M_V103", 64 * 1024);
    auto h = gba::parse_rom(rom.data(), rom.size());
    check_eq  ("flash1m_beats_flash", "save_type",
               static_cast<int>(h.save_type),
               static_cast<int>(gba::SaveType::Flash1M));
}

void eeprom_send_bits(gba::GbaSave& save, uint32_t value, int count) {
    for (int bit = count - 1; bit >= 0; --bit) {
        save.eeprom_write_bit(static_cast<uint16_t>((value >> bit) & 1u));
    }
}

void eeprom_send_read(gba::GbaSave& save, uint32_t block) {
    eeprom_send_bits(save, 0b11, 2);
    eeprom_send_bits(save, block, 14);
    eeprom_send_bits(save, 0, 1);
}

void eeprom_send_write(gba::GbaSave& save, uint32_t block,
                       const uint8_t bytes[8]) {
    eeprom_send_bits(save, 0b10, 2);
    eeprom_send_bits(save, block, 14);
    for (int i = 0; i < 8; ++i) {
        eeprom_send_bits(save, bytes[i], 8);
    }
    eeprom_send_bits(save, 0, 1);
}

void test_eeprom_8k_read_write() {
    gba::GbaSave save;
    save.configure_eeprom(8 * 1024);

    eeprom_send_read(save, 3);
    for (int i = 0; i < 4; ++i) {
        check_eq("eeprom_8k", "blank_dummy", save.eeprom_read_bit(), 0u);
    }
    for (int i = 0; i < 64; ++i) {
        check_eq("eeprom_8k", "blank_data", save.eeprom_read_bit(), 1u);
    }

    const uint8_t pattern[8] = {0x12, 0x34, 0x56, 0x78,
                                0x9a, 0xbc, 0xde, 0xf0};
    eeprom_send_write(save, 3, pattern);
    eeprom_send_read(save, 3);
    for (int i = 0; i < 4; ++i) {
        (void)save.eeprom_read_bit();
    }
    for (int i = 0; i < 8; ++i) {
        uint8_t got = 0;
        for (int bit = 0; bit < 8; ++bit) {
            got = static_cast<uint8_t>((got << 1) | save.eeprom_read_bit());
        }
        check_eq("eeprom_8k", "written_byte", got, pattern[i]);
    }
}

void test_eeprom_persistence_bytes_and_dirty() {
    gba::GbaSave save;
    std::array<uint8_t, 16> persisted{};
    for (std::size_t i = 0; i < persisted.size(); ++i) {
        persisted[i] = static_cast<uint8_t>(0xA0u + i);
    }

    check_bool("eeprom_persist", "load_before_config",
               save.load_eeprom_bytes(persisted.data(), persisted.size()),
               false);
    save.configure_eeprom(8 * 1024);
    check_bool("eeprom_persist", "blank_dirty", save.dirty(), false);
    check_bool("eeprom_persist", "load",
               save.load_eeprom_bytes(persisted.data(), persisted.size()),
               true);
    check_bool("eeprom_persist", "load_dirty", save.dirty(), false);

    auto bytes = save.eeprom_bytes();
    check_eq("eeprom_persist", "size", bytes.size(),
             static_cast<std::size_t>(8 * 1024));
    for (std::size_t i = 0; i < persisted.size(); ++i) {
        check_eq("eeprom_persist", "loaded_prefix", bytes[i], persisted[i]);
    }
    check_eq("eeprom_persist", "loaded_fill", bytes[32], 0xFFu);

    const uint8_t pattern[8] = {0x12, 0x34, 0x56, 0x78,
                                0x9a, 0xbc, 0xde, 0xf0};
    eeprom_send_write(save, 0, pattern);
    check_bool("eeprom_persist", "write_dirty", save.dirty(), true);
    save.clear_dirty();
    eeprom_send_write(save, 0, pattern);
    check_bool("eeprom_persist", "same_write_clean", save.dirty(), false);
}

void test_waitcnt_updates_game_pak_cycles() {
    gba::GbaBus bus;

    // Reset WAITCNT: WS0 N16=4, S16=2; 32-bit combines N+1+S / 2S+1.
    check_eq("waitcnt_cycles", "reset_n16",
             bus.access_cycles(0x08000000u, 2, false), 5u);
    check_eq("waitcnt_cycles", "reset_s16",
             bus.access_cycles(0x08000000u, 2, true), 3u);
    check_eq("waitcnt_cycles", "reset_n32",
             bus.access_cycles(0x08000000u, 4, false), 8u);
    check_eq("waitcnt_cycles", "reset_s32",
             bus.access_cycles(0x08000000u, 4, true), 6u);

    // Golden Sun's observed early-boot write: WS0 N16=3, S16=1,
    // prefetch enabled. Prefetch state is separate; the wait tables change
    // immediately when the MMIO write commits.
    bus.write16(0x04000204u, 0x4014u);
    check_eq("waitcnt_cycles", "configured_n16",
             bus.access_cycles(0x08000000u, 2, false), 4u);
    check_eq("waitcnt_cycles", "configured_s16",
             bus.access_cycles(0x08000000u, 2, true), 2u);
    check_eq("waitcnt_cycles", "configured_n32",
             bus.access_cycles(0x08000000u, 4, false), 6u);
    check_eq("waitcnt_cycles", "configured_s32",
             bus.access_cycles(0x08000000u, 4, true), 4u);

    // The write above enables prefetch before GBAStore16 calls
    // GBAMemoryStall. At the observed cart PC, mGBA turns the raw one-cycle IO
    // access into -2 cycles; the instruction's other terms keep its total
    // positive. Preserve the signed intermediate exactly.
    check_eq("waitcnt_cycles", "same_store_prefetch_stall",
             bus.data_access_cycles(0x04000204u, 2, false, 0x08002E1Cu),
             -2);
}

// The runtime's memory timing table (g_runtime_mem_cost), which block-timed
// game code reads with no check, must match GbaBus::access_cycles after
// every way WAITCNT can change.
bool mem_cost_matches(const gba::GbaBus& bus) {
    for (uint32_t region = 0; region < 16u; ++region)
        for (uint32_t w = 0; w < 2u; ++w)
            for (uint32_t s = 0; s < 2u; ++s)
                if (g_runtime_mem_cost[region][w][s] !=
                    bus.access_cycles(region << 24, w ? 4 : 2, s != 0u))
                    return false;
    return true;
}

void test_mem_cost_table_tracks_waitcnt() {
    gba::GbaBus bus;
    bus.write16(0x04000204u, 0x4014u);  // before attaching
    gbarecomp::set_active_bus(&bus);
    check_bool("mem_cost", "attach", mem_cost_matches(bus), true);
    check_eq("mem_cost", "attach_rom_n16", g_runtime_mem_cost[8][0][0], 4u);

    bus.write16(0x04000204u, 0x0000u);
    check_bool("mem_cost", "write16", mem_cost_matches(bus), true);
    check_eq("mem_cost", "write16_rom_n16", g_runtime_mem_cost[8][0][0], 5u);

    bus.write8(0x04000204u, 0x14u);
    check_bool("mem_cost", "write8_low", mem_cost_matches(bus), true);
    bus.write8(0x04000205u, 0x40u);
    check_bool("mem_cost", "write8_high", mem_cost_matches(bus), true);
    bus.write32(0x04000204u, 0x00000017u);
    check_bool("mem_cost", "write32", mem_cost_matches(bus), true);

    // A savestate restore brings back the saved WAITCNT.
    gbarecomp::debug::SnapshotWriter writer;
    bus.io().serialize(writer);
    bus.write16(0x04000204u, 0x0000u);
    gbarecomp::debug::SnapshotReader reader(writer.buffer().data(),
                                            writer.buffer().size());
    bus.io().deserialize(reader);
    check_eq("mem_cost", "restored_waitcnt", bus.io().waitcnt(), 0x0017u);
    check_bool("mem_cost", "deserialize", mem_cost_matches(bus), true);

    // Detached: every entry is 1, as runtime_mem_cycles answers, and the old
    // bus no longer updates the table.
    gbarecomp::set_active_bus(nullptr);
    bool ones = true;
    for (uint32_t region = 0; region < 16u; ++region)
        for (uint32_t w = 0; w < 2u; ++w)
            for (uint32_t s = 0; s < 2u; ++s)
                ones = ones && g_runtime_mem_cost[region][w][s] == 1u;
    bus.write16(0x04000204u, 0x4014u);
    for (uint32_t region = 0; region < 16u; ++region)
        for (uint32_t w = 0; w < 2u; ++w)
            for (uint32_t s = 0; s < 2u; ++s)
                ones = ones && g_runtime_mem_cost[region][w][s] == 1u;
    check_bool("mem_cost", "detached_ones", ones, true);
}

struct EwramObserverEvent {
    uint32_t addr = 0;
    uint32_t width = 0;
};
EwramObserverEvent ewram_observer_events[8]{};
unsigned ewram_observer_event_count = 0;

void record_ewram_write(uint32_t addr, uint32_t width) {
    if (ewram_observer_event_count >= 8u) return;
    ewram_observer_events[ewram_observer_event_count++] = {addr, width};
}

void test_fast_ewram_write_observer() {
    gba::GbaBus bus;
    gbarecomp::set_active_bus(&bus);
    ewram_observer_event_count = 0;
    for (auto& event : ewram_observer_events) event = {};

    // Install the same observer at both write seams. The inline path must
    // report EWRAM once, IWRAM not at all, and the slow path once without a
    // second fast-path notification.
    g_runtime_fast_ewram_write_observer = &record_ewram_write;
    gba::g_ws_ewram_write_observer = &record_ewram_write;
    bus_write_u8(0x02000100u, 0x12u);
    bus_write_u16(0x02000102u, 0x3456u);
    bus_write_u32(0x02000104u, 0x789ABCDEu);
    bus_write_u16(0x03000100u, 0xBEEFu);

    // Force only EWRAM through the existing slow bridge. Its observer must
    // remain the sole notification for this store.
    g_fast_ewram = nullptr;
    bus_write_u32(0x02000108u, 0x11223344u);

    check_eq("fast_ewram_observer", "event_count",
             ewram_observer_event_count, 4u);
    check_eq("fast_ewram_observer", "first_addr",
             ewram_observer_events[0].addr, 0x02000100u);
    check_eq("fast_ewram_observer", "first_width",
             ewram_observer_events[0].width, 1u);
    check_eq("fast_ewram_observer", "second_width",
             ewram_observer_events[1].width, 2u);
    check_eq("fast_ewram_observer", "third_width",
             ewram_observer_events[2].width, 4u);
    check_eq("fast_ewram_observer", "slow_addr",
             ewram_observer_events[3].addr, 0x02000108u);
    check_eq("fast_ewram_observer", "slow_width",
             ewram_observer_events[3].width, 4u);
    check_eq("fast_ewram_observer", "fast_u8_value",
             bus.read8(0x02000100u), 0x12u);
    check_eq("fast_ewram_observer", "fast_u16_value",
             bus.read16(0x02000102u), 0x3456u);
    check_eq("fast_ewram_observer", "fast_u32_value",
             bus.read32(0x02000104u), 0x789ABCDEu);
    check_eq("fast_ewram_observer", "slow_u32_value",
             bus.read32(0x02000108u), 0x11223344u);

    g_runtime_fast_ewram_write_observer = nullptr;
    gba::g_ws_ewram_write_observer = nullptr;
    gbarecomp::set_active_bus(nullptr);
}

void test_ram_image_common_bus_writer() {
    gba::GbaBus bus;
    ram_image_write_event_count = 0;
    g_runtime_ram_image_write_probe = &record_ram_image_write;
    g_cpu.R[15] = 0x03000198u;
    g_cpu.cpsr = 0u;

    // GbaBus is the direct/interpreter-side write path. Clip overlap exactly
    // as the generated fast path does, and never expose the stored value.
    bus.write16(0x03005B0Bu, 0xAABBu);
    bus.write32(0x03005D58u, 0x11223344u);
    bus.write32(0x02000000u, 0x55667788u);

    check_eq("ram_image_bus_writer", "event_count",
             ram_image_write_event_count, 2u);
    check_eq("ram_image_bus_writer", "first_pc",
             ram_image_write_events[0].pc, 0x03000198u);
    check_eq("ram_image_bus_writer", "first_addr",
             ram_image_write_events[0].addr, 0x03005B0Cu);
    check_eq("ram_image_bus_writer", "first_width",
             ram_image_write_events[0].width, 1u);
    check_eq("ram_image_bus_writer", "second_addr",
             ram_image_write_events[1].addr, 0x03005D58u);
    g_runtime_ram_image_write_probe = nullptr;
}

// Battery extension: host-only buffer beside the chip, outside SAV0, carried
// in its own optional SAVX state section.
void test_save_extension() {
    check_str("save_extension", "path_replace",
              gba::save_extension_path("Saves/Game (France).sav"),
              "Saves/Game (France).sav4-9");
    check_str("save_extension", "path_append",
              gba::save_extension_path("Saves/Game"), "Saves/Game.sav4-9");

    gba::GbaSave save;
    check_eq("save_extension", "none", save.extension_size(), std::size_t{0});
    save.configure_extension(16);
    check_eq("save_extension", "size", save.extension_size(), std::size_t{16});
    check_eq("save_extension", "zeroed", save.extension_data()[5], 0u);
    std::array<uint8_t, 3> in{{1, 2, 3}};
    check_bool("save_extension", "load", save.load_extension_bytes(in.data(), 3), true);
    check_eq("save_extension", "prefix", save.extension_data()[2], 3u);
    check_eq("save_extension", "rest_zero", save.extension_data()[3], 0u);
    check_bool("save_extension", "load_clean", save.extension_dirty(), false);
    std::array<uint8_t, 17> big{};
    check_bool("save_extension", "too_large",
               save.load_extension_bytes(big.data(), big.size()), false);
    save.mark_extension_dirty();
    check_bool("save_extension", "dirty", save.extension_dirty(), true);
    check_bool("save_extension", "chip_dirty_separate", save.dirty(), false);
    save.clear_extension_dirty();
    check_bool("save_extension", "cleared", save.extension_dirty(), false);

    // SAV0 layout is unchanged by the extension.
    gbarecomp::debug::SnapshotWriter with_ext, without_ext;
    save.serialize(with_ext);
    gba::GbaSave plain;
    plain.serialize(without_ext);
    check_eq("save_extension", "sav0_same_size", with_ext.size(), without_ext.size());

    // State round trip through the real save_state/load_state.
    gba::GbaBus bus;
    gba::GbaPpu ppu;
    bus.save().configure_extension(8);
    const std::array<uint8_t, 8> a{{9, 8, 7, 6, 5, 4, 3, 2}};
    bus.save().load_extension_bytes(a.data(), a.size());
    gbarecomp::debug::SnapshotContext ctx;
    ctx.bus = &bus;
    ctx.ppu = &ppu;
    const std::string path =
        (std::filesystem::temp_directory_path() / "gba_save_ext_test.state").string();
    std::string err;
    check_bool("save_extension", "state_saved",
               gbarecomp::debug::save_state(path.c_str(), ctx, &err), true);
    const std::array<uint8_t, 8> b{{1, 1, 1, 1, 1, 1, 1, 1}};
    bus.save().load_extension_bytes(b.data(), b.size());
    check_bool("save_extension", "state_loaded",
               gbarecomp::debug::load_state(path.c_str(), ctx, &err), true);
    check_eq("save_extension", "state_bytes", bus.save().extension_data()[0], 9u);
    check_eq("save_extension", "state_bytes_end", bus.save().extension_data()[7], 2u);
    check_bool("save_extension", "state_marks_dirty", bus.save().extension_dirty(), true);

    // A state taken without an extension leaves a later one untouched.
    gba::GbaBus bare;
    ctx.bus = &bare;
    check_bool("save_extension", "bare_saved",
               gbarecomp::debug::save_state(path.c_str(), ctx, &err), true);
    bare.save().configure_extension(8);
    bare.save().load_extension_bytes(a.data(), a.size());
    check_bool("save_extension", "bare_loaded",
               gbarecomp::debug::load_state(path.c_str(), ctx, &err), true);
    check_eq("save_extension", "absent_untouched", bare.save().extension_data()[0], 9u);
    check_bool("save_extension", "absent_clean", bare.save().extension_dirty(), false);
    std::error_code ec;
    std::filesystem::remove(path, ec);
}

// The host's own part of a state (snapshot.h HostSection).
void test_host_section() {
    namespace dbg = gbarecomp::debug;
    gba::GbaBus bus;
    gba::GbaPpu ppu;
    dbg::SnapshotContext ctx;
    ctx.bus = &bus;
    ctx.ppu = &ppu;
    const auto file = [](const char* name) {
        return (std::filesystem::temp_directory_path() / name).string();
    };
    const std::string without = file("gba_host_none.state"), with = file("gba_host.state");
    std::string err;
    check_bool("host_section", "saved_without",
               dbg::save_state(without.c_str(), ctx, &err), true);

    uint32_t value = 0x12345678u, loaded = 0;
    int absent = 0;
    dbg::set_host_section({[&](dbg::SnapshotWriter& w) { w.u32(value); },
                           [&](dbg::SnapshotReader* r) {
                               if (!r) { ++absent; return; }
                               loaded = r->u32();
                           }});
    check_bool("host_section", "saved", dbg::save_state(with.c_str(), ctx, &err), true);
    value = 1;
    check_bool("host_section", "loaded", dbg::load_state(with.c_str(), ctx, &err), true);
    check_eq("host_section", "value", loaded, 0x12345678u);
    check_eq("host_section", "not_absent", absent, 0);

    // A state from before the section, and one read by a build without it.
    check_bool("host_section", "older_loads",
               dbg::load_state(without.c_str(), ctx, &err), true);
    check_eq("host_section", "older_absent", absent, 1);
    dbg::set_host_section({});
    check_bool("host_section", "unknown_is_skipped",
               dbg::load_state(with.c_str(), ctx, &err), true);

    // One that ends early is the host's to notice; the state still loads.
    bool whole = true;
    dbg::set_host_section({[](dbg::SnapshotWriter& w) { w.u64(7); },
                           [&](dbg::SnapshotReader* r) {
                               if (r) { r->u64(); whole = r->ok(); }
                           }});
    check_bool("host_section", "short_loads",
               dbg::load_state(with.c_str(), ctx, &err), true);
    check_bool("host_section", "short_is_told", whole, false);
    dbg::set_host_section({});
    std::error_code ec;
    for (const std::string& path : {without, with}) std::filesystem::remove(path, ec);
}

// The Lost Age keeps the blend register's value while it shows a picture; the
// bits the console does not have must not come back with it.
void test_unused_register_bits_read_as_zero() {
    gba::GbaIo io;
    struct { uint32_t off; uint16_t expect; } reads[] = {
        {0x008, 0xDFFF}, {0x00C, 0xFFFF}, {0x048, 0x3F3F}, {0x04A, 0x3F3F},
        {0x050, 0x3FFF}, {0x052, 0x1F1F}, {0x064, 0x4000}, {0x0C4, 0x0000},
        {0x132, 0xC3FF},
    };
    for (const auto& r : reads) {
        io.write16(r.off, 0xFFFFu);
        check_eq("unused_bits", "read16", io.read16(r.off), r.expect);
        check_eq("unused_bits", "read8 low", io.read8(r.off), r.expect & 0xFFu);
        check_eq("unused_bits", "read8 high", io.read8(r.off + 1u), r.expect >> 8);
    }
    check_eq("unused_bits", "raw keeps what was written",
             static_cast<uint16_t>(io.raw()[0x50] | io.raw()[0x51] << 8), 0xFFFFu);
}

// No register answers past the first KiB, so what was last fetched is still on the bus. Golden Sun picks a random battle
// from there when its flag for "a battle at every step" is set.
void test_no_register_reads_open_bus() {
    std::vector<uint8_t> rom(0x100);
    for (std::size_t i = 0; i < rom.size(); ++i) rom[i] = static_cast<uint8_t>(i);
    gba::GbaBus bus;
    bus.set_rom(rom.data(), rom.size());
    bus.note_pc(0x08000010u, true);
    check_eq("no_register", "thumb read8", bus.read8(0x04C7C11Bu), 0x15u);
    check_eq("no_register", "thumb read16", bus.read16(0x04000400u), 0x1514u);
    check_eq("no_register", "thumb read32", bus.read32(0x04000400u), 0x15141514u);
    bus.note_pc(0x08000010u, false);
    check_eq("no_register", "arm read32", bus.read32(0x04000400u), 0x1B1A1918u);
    bus.write16(0x04000008u, 0x1234u);
    check_eq("no_register", "a register still answers", bus.read16(0x04000008u), 0x1234u);
}

// The same from code in each memory: what mGBA answered when these instructions ran there. (Only past the registers, 04000400 and up,
// mGBA puts the low half into both halves of a word.)
void test_nothing_there_reads_code() {
    const uint16_t thumb[] = {0x6802, 0x600A, 0x8842, 0x604A, 0x7842, 0x608A, 0x46C0, 0x6802, 0x60CA, 0x8802, 0x610A, 0x78C2, 0x614A, 0x4770};
    const uint32_t arm[] = {0xE5902000u, 0xE5812000u, 0xE1D020B2u, 0xE5812004u, 0xE5D02001u, 0xE5812008u, 0xE12FFF1Eu};
    std::vector<uint8_t> rom(0x2000);
    gba::GbaBus bus;
    bus.set_rom(rom.data(), rom.size());
    struct Place { const char* name; uint32_t at; uint32_t word0, half4, byte8, wordE, half12, byte16; };
    const Place places[] = {
        {"rom",   0x08001000u, 0x88428842u, 0x7842u, 0x46u, 0x88028802u, 0x78C2u, 0x47u},
        {"ewram", 0x02001000u, 0x88428842u, 0x7842u, 0x46u, 0x88028802u, 0x78C2u, 0x47u},
        {"iwram", 0x03001000u, 0x600A8842u, 0x604Au, 0x46u, 0x880260CAu, 0x610Au, 0x47u},
    };
    const auto put = [&](uint32_t at, const void* code, std::size_t size) {
        const auto* bytes = static_cast<const uint8_t*>(code);
        for (std::size_t i = 0; i < size; i += 2) {
            const uint16_t half = static_cast<uint16_t>(bytes[i] | bytes[i + 1] << 8);
            if (at >= 0x08000000u) std::memcpy(&rom[at - 0x08000000u + i], bytes + i, 2);
            else bus.write16(at + static_cast<uint32_t>(i), half);
        }
    };
    for (const auto& p : places) {
        put(p.at, thumb, sizeof thumb);
        put(p.at + 0x40u, arm, sizeof arm);
        for (uint32_t nothing : {0x10000000u, 0x00004000u, 0x01FFFFF0u}) {
            bus.note_pc(p.at, true);
            check_eq(p.name, "thumb read32", bus.read32(nothing), p.word0);
            bus.note_pc(p.at + 0x4u, true);
            check_eq(p.name, "thumb read16", bus.read16(nothing + 2u), p.half4);
            bus.note_pc(p.at + 0x8u, true);
            check_eq(p.name, "thumb read8", bus.read8(nothing + 1u), p.byte8);
            bus.note_pc(p.at + 0xEu, true);
            check_eq(p.name, "thumb read32, odd halfword", bus.read32(nothing), p.wordE);
            bus.note_pc(p.at + 0x12u, true);
            check_eq(p.name, "thumb read16, odd halfword", bus.read16(nothing), p.half12);
            bus.note_pc(p.at + 0x16u, true);
            check_eq(p.name, "thumb read8, odd halfword", bus.read8(nothing + 3u), p.byte16);
            bus.note_pc(p.at + 0x40u, false);
            check_eq(p.name, "arm read32", bus.read32(nothing), 0xE1D020B2u);
            bus.note_pc(p.at + 0x48u, false);
            check_eq(p.name, "arm read16", bus.read16(nothing + 2u), 0xE5D0u);
            bus.note_pc(p.at + 0x50u, false);
            check_eq(p.name, "arm read8", bus.read8(nothing + 1u), 0xFFu);
        }
    }
}

// What the BIOS leaves on its bus. Its Halt waits inside the BIOS, so the game
// goes on through the SWI exit, whichever interrupt woke it. The Broken Seal
// reads byte 5 there, through an empty pointer, for an effect on a person.
void test_bios_bus_after_halt() {
    gba::GbaBus bus;
    gbarecomp::set_active_bus(&bus);
    const auto cpu = g_cpu;
    const int no_bios = g_runtime_no_bios;
    runtime_set_no_bios(1);
    bus.write32(0x03007FFCu, 0x00000138u);  // the handler: straight back
    for (const uint32_t halt : {1u, 0u}) {
        g_cpu.cpsr = 0x1Fu;
        g_cpu.R[13] = 0x03007E00u;
        g_cpu.banked_sp[ARM_BANK_IRQ] = 0x03007FA0u;
        g_runtime_irq_from_halt = halt;
        runtime_irq(0x08001000u);
        check_eq("bios_bus", "goes on where it was", g_cpu.R[15], 0x08001000u);
        check_eq("bios_bus", halt ? "after Halt" : "after an interrupt",
                 bus.bios_open_bus(), halt ? 0xE3A02004u : 0xE55EC002u);
    }
    g_runtime_irq_from_halt = 0u;
    runtime_set_no_bios(no_bios);
    g_cpu = cpu;
    gbarecomp::set_active_bus(nullptr);
}

// While an instruction leaves the cartridge bus alone, the console reads ahead
// (WAITCNT 0x4014: 4 cycles for a first fetch, 2 for the next ones). mGBA's
// totals: 2 cycles each for a load, a store of four registers and a multiply,
// 3 for a load of four; the fetch (2) and a load's internal cycle (1), which
// the game code adds itself, are left out here.
void test_cartridge_read_ahead() {
    gba::GbaBus bus;
    bus.write16(0x04000204u, 0x4014u);
    gbarecomp::set_active_bus(&bus);
    const uint32_t cpsr = g_cpu.cpsr;
    g_cpu.cpsr |= CPSR_T_BIT;
    uint32_t r = 0;

    uint32_t pc = g_cpu.R[15] = 0x08001000u;
    runtime_ld_u32(0x03000000u, 0x03000000u);
    check_eq("read_ahead", "load", g_runtime_data_cost + runtime_fetch_ns_delta(pc, 2u), -1);

    pc = g_cpu.R[15] = 0x08001100u;
    uint32_t c = 0;
    for (uint32_t i = 0; i < 4u; ++i) c += runtime_ldm_u32(0x03000000u + 4u * i, i != 0u, &r);
    check_eq("read_ahead", "load four", c + runtime_fetch_ns_delta(pc, 2u), -1);

    pc = g_cpu.R[15] = 0x08001200u;
    c = 0;
    for (uint32_t i = 0; i < 4u; ++i) c += runtime_stm_u32(pc, 0x03000000u + 4u * i, 0u, i != 0u);
    check_eq("read_ahead", "store four", c + runtime_fetch_ns_delta(pc, 2u), 0);

    g_cpu.R[15] = 0x08001300u;
    check_eq("read_ahead", "multiply", runtime_mul_cycles(1u, 1u, 0u), 0);

    // Code in RAM reads nothing ahead, and leaves nothing to the next
    // instruction on the cartridge.
    pc = g_cpu.R[15] = 0x03001000u;
    c = 0;
    for (uint32_t i = 0; i < 4u; ++i) c += runtime_stm_u32(pc, 0x03000000u + 4u * i, 0u, i != 0u);
    check_eq("read_ahead", "store four from RAM", c, 4);
    pc = g_cpu.R[15] = 0x08001400u;
    check_eq("read_ahead", "nothing left over", runtime_fetch_ns_delta(pc, 2u), 2);

    g_cpu.cpsr = cpsr;
    gbarecomp::set_active_bus(nullptr);
}

// What was read ahead before a savestate is loaded is not read ahead after it.
void test_savestate_forgets_read_ahead() {
    gba::GbaBus bus;
    bus.write16(0x04000204u, 0x4014u);
    gbarecomp::debug::SnapshotWriter writer;
    bus.serialize(writer);
    const uint32_t pc = 0x08001000u;
    const int32_t fresh = bus.prefetch_stall(20, pc);
    check_bool("savestate_read_ahead", "less room right after",
               bus.prefetch_stall(20, pc + 4u) != fresh, true);
    gbarecomp::debug::SnapshotReader reader(writer.buffer().data(), writer.buffer().size());
    bus.deserialize(reader);
    check_eq("savestate_read_ahead", "all of it after a load",
             bus.prefetch_stall(20, pc + 8u), fresh);
}

// The picture being drawn has the video memory first. mGBA's waits.
void test_video_memory_waits() {
    gba::GbaBus bus;
    gba::GbaPpu ppu;
    bus.io().set_ppu(&ppu);
    gbarecomp::set_active_bus(&bus);
    gbarecomp::set_active_ppu(&ppu);
    bus.write16(0x04000000u, 0x0F00u);  // mode 0 with all four backgrounds
    const uint32_t pc = g_cpu.R[15] = 0x03000000u;  // code in RAM: no read-ahead
    check_eq("video_wait", "a free cycle", runtime_st_u16(pc, 0x06000000u, 0x06000000u, 0u), 1);
    ppu.tick(12u);
    check_eq("video_wait", "halfword", runtime_st_u16(pc, 0x06000000u, 0x06000000u, 0u), 13);
    check_eq("video_wait", "word", runtime_st_u32(pc, 0x06000000u, 0x06000000u, 0u), 14);
    check_eq("video_wait", "sprite memory", runtime_st_u16(pc, 0x06010000u, 0x06010000u, 0u), 1);
    check_eq("video_wait", "main RAM", runtime_st_u16(pc, 0x02000000u, 0x02000000u, 0u), 3);
    runtime_ld_u16(0x06000000u, 0x06000000u);
    check_eq("video_wait", "load", g_runtime_data_cost, 13);
    check_eq("video_wait", "clock past the line's end",
             ppu.vram_wait(0x06000000u, 2u, ppu.cycles_until_next_event() + 1u, bus.io().raw()), 0);
    uint32_t value = 0;
    check_eq("video_wait", "first word of a block", runtime_ldm_u32(0x06000000u, 0u, &value), 14);
    check_eq("video_wait", "its next word", runtime_ldm_u32(0x06000004u, 1u, &value), 2);
    armv4t::CPUState cpu{};
    cpu.thumb = true;
    cpu.R[1] = 0x06000000u;
    cpu.R[15] = 0x03000100u;
    uint32_t cycles = 0;
    armv4t::Interpreter::step(cpu, bus, armv4t::ThumbDecoder::decode(0x8008u, cpu.R[15]), &cycles);
    check_eq("video_wait", "interpreted STRH", cycles, 14);
    bus.write16(0x04000000u, 0x0100u);  // one background
    check_eq("video_wait", "one background", runtime_st_u16(pc, 0x06000000u, 0x06000000u, 0u), 2);
    bus.write16(0x04000000u, 0x0F80u);
    check_eq("video_wait", "blanked", runtime_st_u16(pc, 0x06000000u, 0x06000000u, 0u), 1);
    bus.write16(0x04000000u, 0x0F00u);
    ppu.tick(1008u);
    check_eq("video_wait", "HBlank", runtime_st_u16(pc, 0x06000000u, 0x06000000u, 0u), 1);
    for (int line = 0; line < 160; ++line) ppu.tick(1232u);
    ppu.tick(224u);
    check_eq("video_wait", "VBlank", runtime_st_u16(pc, 0x06000000u, 0x06000000u, 0u), 1);
    gbarecomp::set_active_ppu(nullptr);
    gbarecomp::set_active_bus(nullptr);
}

// Interpreted code waits for its own memory: 3 cycles a halfword in the
// console's main RAM. mGBA's totals.
void test_interpreter_waits_for_code() {
    gba::GbaBus bus;
    const struct { const char* what; uint16_t insn; uint32_t cycles; } cases[] = {
        {"mov r0,#1", 0x2001u, 3u},
        {"ldr r0,[r1]", 0x6808u, 5u},
        {"b", 0xE002u, 9u},
        {"beq, not taken", 0xD002u, 3u},
    };
    for (const auto& k : cases) {
        armv4t::CPUState cpu{};
        cpu.thumb = true;
        cpu.R[1] = 0x03000000u;
        cpu.R[15] = 0x02000000u;
        uint32_t cycles = 0;
        armv4t::Interpreter::step(cpu, bus, armv4t::ThumbDecoder::decode(k.insn, cpu.R[15]), &cycles);
        check_eq("interpreter_cycles", k.what, cycles, k.cycles);
    }
}

}  // namespace

int main() {
    set_gs1_test_layout();
    test_minishcap_like();
    test_corrupt_header();
    test_no_save_signature();
    test_sram_signature();
    test_sram_controller_and_snapshot();
    test_sram_snapshot_rejects_size_mismatch();
    test_save_extension();
    test_host_section();
    test_audio_snapshot_rejects_ring_index();
    test_audio_snapshot_rejects_channel_values();
    test_sram_bus_width_and_region_mirroring();
    test_bios_undocumented_io_write();
    test_bios_window_writes_are_ignored();
    test_flash1m_beats_flash();
    test_eeprom_8k_read_write();
    test_eeprom_persistence_bytes_and_dirty();
    test_waitcnt_updates_game_pak_cycles();
    test_mem_cost_table_tracks_waitcnt();
    test_fast_ewram_write_observer();
    test_ram_image_common_bus_writer();
    test_unused_register_bits_read_as_zero();
    test_no_register_reads_open_bus();
    test_nothing_there_reads_code();
    test_bios_bus_after_halt();
    test_cartridge_read_ahead();
    test_savestate_forgets_read_ahead();
    test_video_memory_waits();
    test_interpreter_waits_for_code();
    if (failures) {
        std::printf("\n%d failure(s)\n", failures);
        return 1;
    }
    std::printf("bus_tests (rom header): OK\n");
    return 0;
}
