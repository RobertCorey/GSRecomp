#!/usr/bin/env python3
"""Windows release (64-bit): launcher, both engines, builders and a trimmed compiler.

    python scripts/make_release_windows.py [--version TAG] [--repository OWNER/REPO]
        [--rom TBS.gba --tla-rom TLA.gba] [--no-test]

Run it in MSYS2's MINGW64 shell, with the packages in PACKAGES below. No ROM is
needed: the engines are linked against stand-in game code
(scripts/stand_in_game_code.py). With both ROMs the script also looks for their
bytes in the package (needs numpy) and builds each game with only the package's
own tools; --no-test skips that. The result is a zip in Releases/windows.

make_release.ps1 makes the original project's releases from a developer's own
build folders; this needs nothing but a checkout, so GitHub can run it.
"""
import argparse
import ctypes
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from datetime import date
from pathlib import Path

from release_builder_data import stage
from stage_release_headers import stage_headers

ROOT = Path(__file__).resolve().parents[1]
P = "mingw-w64-x86_64-"
PACKAGES = [P + n for n in ("gcc", "binutils", "cmake", "ninja", "zlib", "python")]
NOTICE_PACKAGES = [P + n for n in (
    "gcc", "gcc-libs", "binutils", "crt", "crt-git", "headers", "headers-git", "gmp", "mpfr", "mpc", "isl",
    "zlib", "zstd", "libiconv", "gettext-runtime", "libwinpthread", "libwinpthread-git")]
# SDL's own build, the version of the Mac and Android downloads. MSYS2's SDL2 is now a layer over SDL3.
SDL = "2.32.10"
SDL_SHA256 = "83a5d74012311edc3c0d40ea6faecbe57ad692aa033fa5dc273cc937e3938ff2"
RUNTIMES = ("SDL2.dll", "libgcc_s_seh-1.dll", "libstdc++-6.dll", "libwinpthread-1.dll")
ASSETS = ("launcher_logo.png", "cartridge_broken_seal.png", "cartridge_lost_age.png")
# folder, build folder, engine target, player target, player program, engine plug-in, builder, game library
GAMES = (
    ("The Broken Seal", "GoldenSunRecomp", "GoldenSunPlayer", "GoldenSunRecomp.exe", "GoldenSunEngine.dll",
     "gsr_builder", "GoldenSunGame.dll"),
    ("The Lost Age", "TLARecomp", "TLAPlayer", "TLARecomp.exe", "TLAEngine.dll", "tla_builder", "TLAGame.dll"),
)
NOTICES = """Third-party software in this folder
===================================

SDL2 (SDL2.dll, the SDL project's own build): zlib license.
https://www.libsdl.org/
Dear ImGui (launcher and in-game menus): MIT license.
https://github.com/ocornut/imgui
dr_flac (music mod FLAC files, built into the engine): public domain or
MIT No Attribution. https://github.com/mackron/dr_libs

The games\\mingw64 folder and the lib*.dll and zlib1.dll files are binaries
from the MSYS2 MinGW-w64 packages listed below, unmodified except that some of
the compiler's programs carry a Windows manifest selecting the UTF-8 code page,
so they accept folder names in any language. GCC and binutils are under the
GNU GPL version 3 (the GCC runtime libraries under the GCC Runtime Library
Exception); GMP, MPFR and MPC under the GNU LGPL; ISL under the MIT license;
zlib under the zlib license; zstd under the BSD license; libiconv and
gettext-runtime under the GNU LGPL; the MinGW-w64 runtime and headers under
the licenses in their packages. The source code of each exact package version
is available from https://repo.msys2.org/mingw/sources/ (and from us on
request).

Package versions:
"""


def run(*args, **kwargs):
    return subprocess.run([str(a) for a in args], check=True, **kwargs)


def output(*args) -> str:
    return run(*args, capture_output=True, text=True).stdout.strip()


def copy(source: Path, target: Path) -> None:
    if not source.is_file():
        raise ValueError(f"{source} is missing")
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def fetch_sdl(work: Path) -> Path:
    """The folder with SDL2's bin, include and lib."""
    name = f"SDL2-devel-{SDL}-mingw.tar.gz"
    archive = work / name
    if not archive.is_file() or hashlib.sha256(archive.read_bytes()).hexdigest() != SDL_SHA256:
        work.mkdir(parents=True, exist_ok=True)
        url = f"https://github.com/libsdl-org/SDL/releases/download/release-{SDL}/{name}"
        with urllib.request.urlopen(url, timeout=120) as answer:
            archive.write_bytes(answer.read())
        if hashlib.sha256(archive.read_bytes()).hexdigest() != SDL_SHA256:
            raise ValueError(f"{name} is not the file expected.")
    with tarfile.open(archive) as tar:
        tar.extractall(work, filter="data")
    return work / f"SDL2-{SDL}/x86_64-w64-mingw32"


def check_libraries(package: Path, objdump: Path) -> None:
    """Every DLL a program names is beside it or part of Windows; Windows itself would not say which is missing."""
    made_later = {game[6].lower() for game in GAMES}    # from the player's ROM
    system = Path(os.environ["SystemRoot"], "System32")
    missing = []
    for path in sorted([*package.rglob("*.exe"), *package.rglob("*.dll")]):
        name = path.relative_to(package).as_posix()
        if name.startswith("games/mingw64/"):       # stage_compiler follows these itself
            continue
        for dll in re.findall(r"DLL Name: (\S+)", output(objdump, "-p", path)):
            if not (dll.lower().startswith("api-ms-win-") or dll.lower() in made_later
                    or (path.parent / dll).is_file() or (system / dll).is_file()):
                missing.append(f"{name} needs {dll}")
    if missing:
        raise ValueError("not in the package: " + "; ".join(missing))


def set_manifest(program: Path, manifest: bytes) -> None:
    """Give a program the UTF-8 manifest (Windows resource type 24, number 1) in place of its own."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    word, pointer = ctypes.c_ushort, ctypes.c_void_p
    k.LoadLibraryExW.restype = k.BeginUpdateResourceW.restype = pointer
    k.LoadLibraryExW.argtypes = [ctypes.c_wchar_p, pointer, ctypes.c_uint32]
    k.FreeLibrary.argtypes = [pointer]
    k.BeginUpdateResourceW.argtypes = [ctypes.c_wchar_p, ctypes.c_int]
    k.UpdateResourceW.argtypes = [pointer, pointer, pointer, word, ctypes.c_char_p, ctypes.c_uint32]
    k.EndUpdateResourceW.argtypes = [pointer, ctypes.c_int]
    each = ctypes.WINFUNCTYPE(ctypes.c_int, pointer, pointer, pointer, word, pointer)
    k.EnumResourceLanguagesW.argtypes = [pointer, pointer, pointer, each, pointer]
    languages = []

    def found(_module, _type, _name, language, _param):
        languages.append(language)
        return 1

    module = k.LoadLibraryExW(str(program), None, 2)   # as data
    if not module:
        raise ctypes.WinError(ctypes.get_last_error())
    k.EnumResourceLanguagesW(module, 24, 1, each(found), None)
    k.FreeLibrary(module)
    update = k.BeginUpdateResourceW(str(program), 0)
    if not update:
        raise ctypes.WinError(ctypes.get_last_error())
    for language in languages:
        k.UpdateResourceW(update, 24, 1, language, None, 0)
    if not k.UpdateResourceW(update, 24, 1, 0, manifest, len(manifest)) or not k.EndUpdateResourceW(update, 0):
        raise ctypes.WinError(ctypes.get_last_error())


def stage_compiler(mingw: Path, target: Path, engine_include: Path, stand_ins: list[Path], work: Path) -> None:
    """Exactly the files of GCC that building a game opens."""
    gxx = mingw / "bin/g++.exe"
    machine, version = output(gxx, "-dumpmachine"), output(gxx, "-dumpfullversion")
    lib = f"lib/gcc/{machine}/{version}"
    copied = set()

    def take(name: str) -> None:
        if name not in copied:
            copy(mingw / name, target / name)
            copied.add(name)

    programs = ["bin/g++.exe", *(f"{lib}/{n}" for n in ("cc1plus.exe", "collect2.exe", "lto-wrapper.exe",
                                                        "liblto_plugin.dll")),
                f"{machine}/bin/as.exe", f"{machine}/bin/ld.exe"]
    for name in programs:
        take(name)
    for name in ("crtbegin.o", "crtend.o", "libgcc.a", "libgcc_eh.a"):
        take(f"{lib}/{name}")
    for name in ("dllcrt2.o", "crt2.o", "libadvapi32.a", "libgcc_s.a", "libkernel32.a", "libmingw32.a",
                 "libmingwex.a", "libmsvcrt.a", "libmoldname.a", "libpthread.dll.a", "libpthread.a",
                 "libshell32.a", "libstdc++.dll.a", "libuser32.a", "bfd-plugins/liblto_plugin.dll"):
        take(f"lib/{name}")
    queue = list(programs)                      # every MinGW DLL they load, and those load
    while queue:
        text = output(mingw / "bin/objdump.exe", "-p", mingw / queue.pop())
        for dll in re.findall(r"DLL Name: (\S+)", text):
            name = f"bin/{dll}"
            if name not in copied and (mingw / name).is_file():
                take(name)
                queue.append(name)
    manifest = (ROOT / "scripts/windows_utf8.manifest").read_bytes()
    for name in programs:
        if name.endswith(".exe") and b"activeCodePage" not in (target / name).read_bytes():
            set_manifest(target / name, manifest)
            if b"activeCodePage" not in (target / name).read_bytes():
                raise ValueError(f"{name} did not take the UTF-8 manifest.")
    # The headers: what the lines "#include <...>" of the game code open. The builder's own
    # precompiled header has the same ones (player_builder/builder_main.cpp).
    probe = work / "headers.cpp"
    probe.write_text(output(sys.executable, ROOT / "scripts/release_include_lines.py", *stand_ins) +
                     '\n#include "runtime_arm.h"\n', encoding="ascii")
    rule = output(gxx, "-DNDEBUG", "-std=c++20", "-Og", "-DGBARECOMP_OUTLINE_BUS=1", f"-I{engine_include}",
                  "-M", probe)
    root = os.path.normcase(os.path.realpath(mingw)) + os.sep
    for word in re.split(r"(?<!\\)\s+", rule.replace("\\\n", " ")):
        path = os.path.realpath(word.replace("\\ ", " "))
        if os.path.normcase(path).startswith(root) and os.path.isfile(path):
            take(path[len(root):].replace("\\", "/"))
    if "include/stdint.h" not in copied or not any(name.endswith("/cstdint") for name in copied):
        raise ValueError("The compiler's headers were not found.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", default="dev")
    parser.add_argument("--repository", default="Shmargus/GSRecomp")
    parser.add_argument("--rom", type=Path)
    parser.add_argument("--tla-rom", type=Path)
    parser.add_argument("--no-test", action="store_true")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9._-]+", args.version):
        parser.error("Use a version tag of letters, digits, dot, underscore or hyphen.")
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", args.repository):
        parser.error("Repository must be a GitHub owner/repository name.")
    roms = [p.resolve() for p in (args.rom, args.tla_rom) if p]
    if len(roms) == 1 or not all(p.is_file() for p in roms):
        parser.error("Give both ROMs or none.")
    gxx = shutil.which("g++")
    if os.name != "nt" or not gxx or not (Path(gxx).parent / "cc.exe").is_file():
        raise ValueError("Run this in MSYS2's MINGW64 shell with: pacman -S " + " ".join(PACKAGES))
    mingw = Path(gxx).resolve().parent.parent
    if int(output(gxx, "-dumpversion").split(".")[0]) < 15:
        raise ValueError("GCC 15 or newer is needed.")

    work = ROOT / "The Broken Seal/build/windows-release"
    jobs = os.environ.get("CMAKE_BUILD_PARALLEL_LEVEL") or str(os.cpu_count())
    os.environ.setdefault("MAKE", str(mingw / "bin/mingw32-make.exe"))   # GCC's parallel link asks for it
    sdl = fetch_sdl(work / "sdl")
    common = ["-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
              f"-DCMAKE_C_COMPILER={(mingw / 'bin/cc.exe').as_posix()}",
              f"-DCMAKE_CXX_COMPILER={(mingw / 'bin/c++.exe').as_posix()}",
              f"-DGBARECOMP_ROOT={(ROOT / 'engine').as_posix()}",
              f"-DSDL2_INCLUDE_DIR={(sdl / 'include/SDL2').as_posix()}",
              f"-DSDL2_LIBRARY={(sdl / 'lib/libSDL2.dll.a').as_posix()}",
              # zlib1.dll, which the launcher's updater knows; the plain name now links MSYS2's libz-1.dll.
              f"-DZLIB_LIBRARY={(mingw / 'lib/libzlib1.dll.a').as_posix()}",
              # This computer's folder names stay out of the programs, in __FILE__ and in the
              # engine's own search path.
              f"-DCMAKE_CXX_FLAGS=-ffile-prefix-map={ROOT.as_posix()}=.",
              f"-DCMAKE_C_FLAGS=-ffile-prefix-map={ROOT.as_posix()}=.", "-DGBARECOMP_SHIM_SOURCE_DIR=.",
              "-DCMAKE_CXX_FLAGS_RELEASE=-O2 -DNDEBUG", "-DCMAKE_C_FLAGS_RELEASE=-O2 -DNDEBUG",
              "-DGSR_STAND_IN_GAME_CODE=ON", f"-DGSR_RELEASE_VERSION={args.version}",
              f"-DGSR_RELEASE_REPOSITORY={args.repository}",
              f"-DGSR_REPORT_HOST={os.environ.get('GSR_REPORT_HOST', '')}"]
    builds = [work / "broken-seal", work / "lost-age"]
    codes = [work / "stand-in-tbs", work / "stand-in-tla"]
    for game, code in zip(("tbs", "tla"), codes):
        run(sys.executable, ROOT / "scripts/stand_in_game_code.py", game, code)
    tbs, tla = (code.as_posix() for code in codes)
    options = [
        ["-DGSR_BUILD_LOCAL_RUNNER=ON", "-DGSR_SPLIT_GAME_CODE=ON", "-DGSR_ENABLE_LTO=ON",
         f"-DGSR_LTO_JOBS={jobs}", "-DGSR_DEBUG_SYMBOLS=OFF", "-DGSR_RELEASE_LAUNCHER=ON",
         f"-DGSR_GAME_CODE_ROOT={tbs}", f"-DGSR_GENERATED_DIR={tbs}/main", f"-DGSR_OVERLAY_ROOT={tbs}",
         f"-DGSR_STAMPS_DIR={tbs}/stamps"],
        ["-DTLA_SPLIT_GAME_CODE=ON", "-DTLA_ENABLE_LTO=ON", f"-DTLA_LTO_JOBS={jobs}",
         f"-DTLA_GENERATED_DIR={tla}/main"],
    ]
    for (game, engine, player, _, _, builder, _), build, extra in zip(GAMES, builds, options):
        print(f"Building {game}", flush=True)
        run("cmake", "-S", ROOT / game, "-B", build, *common, *extra, stdout=subprocess.DEVNULL)
        targets = [engine, player, builder, "gba_recompile"] + (["GoldenSunCollection"] if game == GAMES[0][0] else [])
        run("cmake", "--build", build, "--parallel", jobs, "--target", *targets)

    print("Assembling the package", flush=True)
    package = work / "package/Golden Sun Recompiled"
    shutil.rmtree(package.parent, ignore_errors=True)
    copy(builds[0] / "GoldenSunCollection.exe", package / "GoldenSunLauncher.exe")
    for name in ASSETS:
        copy(ROOT / "assets" / name, package / "assets" / name)
    for name in (*RUNTIMES, "zlib1.dll"):
        copy((sdl if name == "SDL2.dll" else mingw) / "bin" / name, package / name)
    stage(ROOT, package, "both")
    for (game, engine, _, program, plugin, builder, _), build in zip(GAMES, builds):
        folder = package / "games" / game
        for name in (program, plugin):
            copy(build / name, folder / name)
        for name in RUNTIMES:
            copy((sdl if name == "SDL2.dll" else mingw) / "bin" / name, folder / name)
        copy(build / f"{builder}.exe", folder / "builder/gsr_builder.exe")
        copy(next(build.rglob("gba_recompile.exe")), folder / "builder/gba_recompile.exe")
        copy(build / f"lib{engine}_api.a", folder / f"builder/engine/lib{engine}_api.a")
        stage_headers(ROOT / "engine", folder)
    # GCC finds Windows' headers at bin/../../mingw64/include: the name matters.
    stage_compiler(mingw, package / "games/mingw64", package / "games/The Broken Seal/builder/engine/include",
                   codes, work)
    for program in [package / "GoldenSunLauncher.exe",
                    *(package / "games" / g[0] / n for g in GAMES for n in (g[3], g[4]))]:
        run(mingw / "bin/strip.exe", "--strip-debug", program)
    listed = subprocess.run(["pacman", "-Q", *NOTICE_PACKAGES], capture_output=True, text=True).stdout
    if P + "gcc " not in listed or P + "binutils " not in listed:
        raise ValueError("pacman does not know the versions of the compiler's packages.")
    (package / "THIRD_PARTY_NOTICES.txt").write_text(NOTICES + listed, encoding="ascii")
    copy(ROOT / "engine/LICENSE", package / "licenses/ENGINE_LICENSE.txt")
    copy(ROOT / "engine/THIRD_PARTY_ATTRIBUTION.md", package / "licenses/THIRD_PARTY_ATTRIBUTION.md")
    for path in (ROOT / "licenses").glob("*-OFL.txt"):
        copy(path, package / "licenses" / path.name)
    (package / "licenses/README.txt").write_text(
        "The engine is copyright Matthew Stan and uses the PolyForm Noncommercial License 1.0.0. "
        "See ENGINE_LICENSE.txt and THIRD_PARTY_ATTRIBUTION.md.\n", encoding="ascii")
    copy(ROOT / "scripts/release/README.txt", package / "README.txt")
    copy(ROOT / "scripts/release/MUSIC_README.txt", package / "Music/README.txt")

    print("Checking the package", flush=True)
    own_path = str(ROOT).encode()
    named = [path.relative_to(package).as_posix() for path in sorted(package.rglob("*")) if path.is_file()
             and any(form in path.read_bytes() for form in {own_path, own_path.replace(b"\\", b"/")})]
    if named:
        raise ValueError(f"This computer's folder names are in {', '.join(named)}")
    check_libraries(package, mingw / "bin/objdump.exe")
    clean = dict(os.environ, PATH=os.path.join(os.environ["SystemRoot"], "System32"))   # no MinGW on it
    run(package / "GoldenSunLauncher.exe", "--check-update-package", env=clean)
    scan = [part for rom in roms for part in ("--rom", rom)]
    run(sys.executable, ROOT / "scripts/check_release_package.py", *scan, package)
    if roms and not args.no_test:
        for (game, *_, library), rom in zip(GAMES, roms):
            print(f"Building {game} with only the package's tools", flush=True)
            test = work / "test"
            shutil.rmtree(test, ignore_errors=True)
            test.mkdir()
            run(package / "games" / game / "builder/gsr_builder.exe", "--rom", rom, "--out", test,
                "--work", test / "work", env=clean)
            if not (test / library).is_file():
                raise ValueError(f"No {library}. Log: {test / 'work/build-log.txt'}")
            shutil.rmtree(test)

    suffix = "" if args.version == "dev" else f"-{args.version}"
    archive = ROOT / "Releases/windows" / f"GoldenSunRecompiled-windows-x64{suffix}-{date.today()}.zip"
    archive.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in sorted(package.rglob("*")):
            if path.is_file():
                z.write(path, path.relative_to(package.parent).as_posix())
    print(f"Download: {archive} ({archive.stat().st_size / 2**20:.0f} MB)")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        # "::error::" shows it on the page of a GitHub run, whose log only the owner can read.
        sys.exit(("::error::" if os.environ.get("GITHUB_ACTIONS") else "") + f"The Windows release stopped: {error}")
