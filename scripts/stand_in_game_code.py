#!/usr/bin/env python3
"""Write stand-in game code, so the engines can be built without a ROM.

    python scripts/stand_in_game_code.py tbs <folder>
    python scripts/stand_in_game_code.py tla <folder>

A release ships each game's engine, never its game code: the player's own
computer makes that from their ROM (player_builder/). But the engine is linked
against a game code library, which until now had to come from a ROM. This
writes a library's worth of source with the same names and nothing in it:

  * every table the engine reads, empty;
  * one reference to every engine function and variable that translated code
    can use, so the engine exports them for the player's library.

The names come from config/, the engine's headers and the translator. No ROM is read. An engine built
this way cannot play until it stands beside a library made from a ROM.
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTE = "// Stand-in game code (scripts/stand_in_game_code.py): names only, nothing from a game.\n"
# tools/tla_mixer_variants.py and tools/tla_battle_blitters.py name these.
TLA_VARIANTS = ("mixa0", "mixa1", "mixa2", "mixb0", "mixb1", "mixb2", "mixb3", "mixc1")
TLA_FAMILIES = tuple(f"blit{n}" for n in range(18))


def engine_names() -> list[str]:
    """Every engine name that can turn up in translated code: those in the headers it
    includes, in the translator and in the block timing pass. Some are not engine symbols
    (inline helpers); the linkers skip those (see main_program)."""
    engine = ROOT / "engine/src"
    sources = [engine / "armv4t/runtime_arm.h", engine / "armv4t/runtime_arm_types.h",
               *sorted((engine / "recompile").glob("*.cpp")),
               ROOT / "player_builder/block_timing.cpp", ROOT / "scripts/block_timing.py"]
    names = set()
    for path in sources:
        text = re.sub(r"(^|\s)//[^\n]*", " ", path.read_text(encoding="utf-8"))
        names.update(re.findall(r"\b(?:g|runtime|arm|bus)_[a-z]\w*", text))
    for expected in ("g_cpu", "g_runtime_mem_cost", "runtime_dispatch_tail", "runtime_bus_read_u32"):
        if expected not in names:
            raise ValueError(f"{expected} is no longer in the sources this reads the names from.")
    return sorted(names)


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = NOTE + text
    if not path.is_file() or path.read_text(encoding="ascii") != text:
        path.write_text(text, encoding="ascii", newline="\n")


def tables(folder: Path, prefix: str, image: bool) -> None:
    """One translated image's files: recompiled.h, recompiled.cpp, dispatch_table.cpp."""
    write(folder / "recompiled.h", "#pragma once\n")
    write(folder / "recompiled.cpp", '#include "runtime_arm.h"\n#include "recompiled.h"\n')
    text = ('#include <cstdint>\n#include "recompiled.h"\n'
            "struct DispatchEntry { uint32_t addr; uint8_t thumb; void (*fn)(void); };\n"
            f'extern "C" const DispatchEntry {prefix}kDispatchTable[] = {{{{0u, 0u, nullptr}}}};\n'
            f'extern "C" const unsigned {prefix}kDispatchTableLen = 0;\n')
    if image:
        text += (f'extern "C" const uint32_t {prefix}kImageOrigin = 0u;\n'
                 f'extern "C" const uint32_t {prefix}kImageSize = 0u;\n')
    write(folder / "dispatch_table.cpp", text)


def main_program(folder: Path) -> None:
    tables(folder, "", False)
    (folder / "recompiled.cpp").unlink()
    names = engine_names()
    # Weak on Linux, where a plain reference to a name the engine lacks stops its link. The
    # other linkers do not mind, and Windows' export list takes only plain references.
    write(folder / "recompiled_000.cpp",
          "#if defined(__ELF__)\n#define NAME(n) extern \"C\" __attribute__((weak)) char n[];\n"
          "#else\n#define NAME(n) extern \"C\" char n[];\n#endif\n" +
          "".join(f"NAME({name})\n" for name in names) +
          'extern "C" const void* const gsr_stand_in_engine_names[] = {\n' +
          "".join(f"    {name},\n" for name in names) + "};\n")
    write(folder / "symbol_map.cpp",
          "#include <cstdint>\nstruct GbaSymbol { uint32_t addr; const char* name; };\n"
          'extern "C" void gba_symbol_register_cart(const GbaSymbol* tab, unsigned count);\n'
          "static const GbaSymbol kNone[] = {{0u, \"\"}};\n"
          "namespace { struct Install { Install() { gba_symbol_register_cart(kNone, 0u); } } install; }\n")


def broken_seal(out: Path) -> None:
    config = ROOT / "The Broken Seal/config/usa"
    main_program(out / "main")
    for line in (config / "game_code_plan.txt").read_text(encoding="utf-8").splitlines():
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        kind = words[0]
        if kind == "transient":
            tables(out / words[1], words[3], len(words) > 4)
        elif kind.startswith("synth_"):
            variant = words[1].lower().removeprefix("0x")
            tables(out / f"{kind}_{variant}", f"gsr_{kind}_{variant}_", False)
        elif kind == "stamps":
            tables(out / "stamps", "gsr_stamps_", True)
            write(out / "stamps/stamp_registry.cpp",
                  "#include <cstdint>\n"
                  "struct GsrStampVariant { std::uint32_t offset, length; const char* sha1; };\n"
                  'extern "C" const GsrStampVariant gsr_stamps_kVariants[] = {{0u, 0u, ""}};\n'
                  'extern "C" const unsigned gsr_stamps_kVariantCount = 0u;\n')
        elif kind not in ("main", "overlays"):
            raise ValueError(f"game_code_plan.txt has a new kind of line: {line}")
    registry = (config / "overlay-registry.inc").read_text(encoding="utf-8")
    for name in re.findall(r"^GSR_OVERLAY\((\w+),", registry, re.M):
        tables(out / f"overlay_{name}", f"gsr_overlay_{name}_", False)


def lost_age(out: Path) -> None:
    game = ROOT / "The Lost Age"
    sys.path.insert(0, str(game / "tools"))
    from tla_recompile import reloc_entries
    main_program(out / "main")
    lines = []
    for config in sorted((game / "config/tla/reloc").glob("*.toml")):
        tables(out / "reloc" / config.stem, config.stem + "_", True)
        lines += reloc_entries(config)[1]
    for kind, names in (("VARIANT", TLA_VARIANTS), ("FAMILY", TLA_FAMILIES)):
        for name in names:
            folder = out / "reloc" / name
            tables(folder, name + "_", True)
            text = f'#include <cstdint>\nextern "C" const uint8_t {name}_kExpected[] = {{0u}};\n'
            if kind == "FAMILY":
                text += (f'extern "C" const uint32_t {name}_kSizes[] = {{0u}};\n'
                         f'extern "C" const unsigned {name}_kCount = 0u;\n'
                         f'extern "C" const uint32_t {name}_kStride = 0u;\n')
            write(folder / "expected.cpp", text)
            lines.append(f"TLA_{kind}({name})")
    write(out / "reloc/tla_reloc_images.inc", "\n".join(lines) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("game", choices=("tbs", "tla"))
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    (broken_seal if args.game == "tbs" else lost_age)(args.folder)


if __name__ == "__main__":
    main()
