#!/usr/bin/env python3
"""Prove that a release package holds nothing from the games. Needs no ROM.

    python scripts/check_release_package.py <zip, apk or folder> [...]
    python scripts/check_release_package.py --rom A.gba --rom B.gba <package>

Every file must be explained, or the check fails:

  * a file from this checkout, byte for byte (configs, headers, pictures, notes);
  * one of our programs, by its exact name and place;
  * a file of the bundled compiler, inside the compiler's own folder, and of a
    kind a compiler has;
  * one of the few files the packaging writes itself, listed below.

So a ROM, a save, a picture or a built game has no place to hide under a new
name. Every file, the compiler's too, is also read for what a built game or a
ROM always holds: the names of translated functions and the cartridge header.
A zip inside a package (the Android app's payload) is opened as well.

The launcher must take its updates from a page of ours, not the original
project's, whose next release would replace this build; and it must not have a
bug report server built in.

--rom adds release_rom_scan.py: no run of a ROM's bytes in any file of ours
(needs numpy; run it before sharing, on a computer that has the ROMs).
"""
import argparse
import hashlib
import io
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GAME = r"games/(The Broken Seal|The Lost Age)/"
LIBRARIES = r"(SDL2|libgcc_s_seh-1|libstdc\+\+-6|libwinpthread-1|zlib1)\.dll"

# Our programs, and the libraries beside them.
PROGRAMS = re.compile("|".join((
    r"GoldenSunLauncher(\.exe)?", LIBRARIES,
    r"games/The Broken Seal/(GoldenSunRecomp(\.exe)?|GoldenSunEngine\.dll)",
    r"games/The Lost Age/(TLARecomp(\.exe)?|TLAEngine\.dll)",
    GAME + r"builder/(gsr_builder|gba_recompile)(\.exe)?",
    r"games/The Broken Seal/builder/engine/libGoldenSunRecomp_api\.a",
    r"games/The Lost Age/builder/engine/libTLARecomp_api\.a",
    GAME + LIBRARIES, GAME + r"libSDL2-2\.0\.0\.dylib",
    # Mac app, outside the collection folder
    r"Contents/MacOS/GoldenSunLauncher", r"Contents/Frameworks/libSDL2-2\.0\.0\.dylib",
    # Android app
    r"classes\.dex", r"lib/arm64-v8a/lib(main|SDL2|c\+\+_shared|gs_engine|tla_engine|gsr_builder"
    r"|tla_builder|gba_recompile|llvm)\.so",
)))
# What the packaging writes itself: notices, and what an app needs to be one.
WRITTEN = re.compile("|".join((
    r"THIRD_PARTY_NOTICES\.txt", GAME + r"THIRD_PARTY_NOTICES\.txt", r"licenses/README\.txt",
    r"licenses/(LLVM_LICENSE|SDL2_LICENSE|ANDROID_NDK_NOTICE)\.txt", r"package-id\.txt",
    r"Contents/Info\.plist", r"Contents/_CodeSignature/CodeResources", r"Contents/Resources/AppIcon\.icns",
    r"AndroidManifest\.xml", r"resources\.arsc", r"META-INF/[A-Z0-9_]+\.(SF|RSA|MF)",
    r"res/[\w-]+/(ic_launcher|ic_launcher_foreground|tv_banner)\.(xml|png)",
)))
# The compilers, and the kinds of file they hold. C++'s own headers have no ending.
COMPILER = re.compile(r"(games/mingw64|toolchain|" + GAME + r"builder/toolchain)/(.+)")
COMPILER_KINDS = re.compile(r"(^|/)[\w+-]+$|\.(h|hpp|hh|tcc|inc|inl|def|modulemap|o|a|so|so\.[\d.]+|dll|exe"
                            r"|imp|ld|x\w*|spec|specs|cppm|json|py|txt)$")
# In every program and library made from a ROM, in no program of ours.
GAME_MARKS = {
    "names of translated game functions": re.compile(rb"gf_(tfunc|resume|afunc|func)_0[0-9a-fA-F]{7}"),
    "a cartridge header": re.compile(rb"(Golden_Sun_A|GOLDEN_SUN_[AB])AG[SF][A-Z]"),
}
LAUNCHER = re.compile(r"(Contents/MacOS/)?GoldenSunLauncher(\.exe)?|lib/arm64-v8a/libmain\.so")
ORIGINAL = b"Shmargus/GSRecomp"
FORBIDDEN = re.compile(r"\.(gba|agb|sav|srm|state\w*|ss\d|ini|flac|wav|mid|bmp|jpg|cpp|zip)$"
                       r"|(GoldenSunGame|TLAGame)\.|(^|/)bios", re.I)
REQUIRED = ("README.txt", "THIRD_PARTY_ATTRIBUTION.md", "ENGINE_LICENSE.txt")


def checkout_files() -> dict[str, str]:
    """SHA-256 of every file of this checkout that Git knows, and its name."""
    names = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "-co", "--exclude-standard"],
                           check=True, capture_output=True).stdout.decode("utf-8").split("\0")
    paths = [ROOT / name for name in names if name]
    hashes = {}
    for path in paths:
        if path.is_file():
            data = path.read_bytes()
            for form in {data, data.replace(b"\r\n", b"\n")}:   # a Windows checkout may differ in these
                hashes[hashlib.sha256(form).hexdigest()] = path.relative_to(ROOT).as_posix()
    return hashes


def files_of(package: Path):
    """(name, bytes) of every file, with nested zips opened. A link counts as wrong."""
    if package.is_dir():
        for path in sorted(package.rglob("*")):
            name = path.relative_to(package).as_posix()
            if path.is_symlink():
                yield name, None
            elif path.is_file():
                yield name, path.read_bytes()
        return
    yield from zip_files(package.read_bytes(), "")


def zip_files(data: bytes, prefix: str):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for member in archive.infolist():
            if member.is_dir():
                continue
            name = prefix + member.filename
            if (member.external_attr >> 28) == 0xA:
                yield name, None
            elif name == "assets/payload.zip":
                yield from zip_files(archive.read(member), "payload!")
            else:
                yield name, archive.read(member)


def place(name: str) -> str:
    """The name without the folders that differ between the platforms' packages."""
    name = name.removeprefix("payload!")
    name = re.sub(r"^(Golden Sun Recompiled|Golden Sun Recompiled\.app)/", "", name)
    return name.removeprefix("Contents/Resources/collection/")


def launcher_problems(data: bytes) -> list[str]:
    """What the launcher was built with (launcher/launcher_online.h), read from the text in it."""
    text = data.replace(b"\0", b"")                         # Windows writes some text with two bytes a letter
    problems = []
    pages = set(re.findall(rb"/repos/([\w.-]+/[\w.-]+)/releases", text))
    if not pages:
        problems.append("does not say which GitHub page it takes updates from")
    if ORIGINAL in pages:
        problems.append("takes updates from the original project: build with --repository OWNER/GSRecomp")
    # Only a launcher with a server (GSR_REPORT_HOST) keeps the code that sends to it.
    if b"X-GSR-Client" in text:
        problems.append("has a bug report server built in: build without GSR_REPORT_HOST and local/report_host.txt")
    return problems


def check(package: Path, ours: dict[str, str]) -> list[str]:
    launchers = 0
    problems, counts, seen = [], dict.fromkeys(("ours", "programs", "compiler", "written"), 0), set()
    for full, data in files_of(package):
        name = place(full)
        seen.add(name.rsplit("/", 1)[-1])
        if data is None:
            problems.append(f"{full}: a link; what it leads to cannot be checked")
            continue
        compiler = COMPILER.fullmatch(name)
        if FORBIDDEN.search(name):
            problems.append(f"{full}: this kind of file never belongs in a release")
        elif compiler:
            counts["compiler"] += 1
            if not COMPILER_KINDS.search(name):
                problems.append(f"{full}: not a kind of file a compiler has")
        elif PROGRAMS.fullmatch(name):
            counts["programs"] += 1
        elif WRITTEN.fullmatch(name):
            counts["written"] += 1
        elif hashlib.sha256(data).hexdigest() in ours or \
                hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest() in ours:
            counts["ours"] += 1
        else:
            problems.append(f"{full}: not a file of this checkout, nor one that a release is known to hold")
        if LAUNCHER.fullmatch(name):
            launchers += 1
            problems += [f"{full}: {problem}" for problem in launcher_problems(data)]
        for what, mark in GAME_MARKS.items():
            if mark.search(data):
                problems.append(f"{full}: holds {what}")
    if not counts["programs"]:
        problems.append("no launcher or engine: this is not a release package")
    elif launchers != 1:
        problems.append(f"{launchers} launchers instead of one")
    problems += [f"{name} is missing" for name in REQUIRED if name not in seen]
    print(f"{package.name}: {counts['ours']} files from the source, {counts['programs']} programs, "
          f"{counts['compiler']} compiler files, {counts['written']} notices and app files")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("packages", nargs="+", type=Path)
    parser.add_argument("--rom", action="append", default=[], type=Path)
    args = parser.parse_args()
    ours = checkout_files()
    failed = False
    for package in args.packages:
        problems = check(package, ours)
        for line in problems[:20]:
            print(("::error::" if os.environ.get("GITHUB_ACTIONS") else "  FAIL ") + line)
        if len(problems) > 20:
            print(f"  and {len(problems) - 20} more")
        if args.rom:
            command = [sys.executable, str(ROOT / "scripts/release_rom_scan.py")]
            for rom in args.rom:
                command += ["--rom", str(rom)]
            sys.stdout.flush()
            if subprocess.run([*command, "--skip", "mingw64", "--skip", "toolchain", str(package)]).returncode:
                problems.append("ROM bytes")
        print("  clean" if not problems else "  NOT CLEAN")
        failed |= bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
