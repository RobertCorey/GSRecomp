#!/bin/bash
# Mac release (Apple Silicon): "Golden Sun Recompiled.app" with the launcher,
# both game engines and the tools that build the games on the player's Mac.
#   scripts/make_release_macos.sh [--rom <The Broken Seal> --tla-rom <The Lost Age>]
# No ROM is needed: the engines are linked against stand-in game code
# (scripts/stand_in_game_code.py). With both ROMs the script also looks for
# their bytes in the app and tests the packaged builders (--no-test skips that).
#
# Needs Apple's Command Line Tools, cmake and ninja (Homebrew), and a Python
# ($PYTHON, default python3) with numpy if ROMs are given. SDL2 is built from
# its source release, so the app runs on macOS $MACOSX_DEPLOYMENT_TARGET
# (default below) and later, whatever this Mac runs. The app is signed ad hoc,
# so macOS asks players to allow it once (System Settings > Privacy & Security
# > Open Anyway).
set -euo pipefail

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
tbs="$root/The Broken Seal"
tla="$root/The Lost Age"
engine="$root/engine"
python=${PYTHON:-python3}
version=${GSR_RELEASE_VERSION:-dev}
repository=${GSR_RELEASE_REPOSITORY:-Shmargus/GSRecomp}
rom=${GSR_ROM:-}
tla_rom=${TLA_ROM:-}
test_build=1
export MACOSX_DEPLOYMENT_TARGET=${MACOSX_DEPLOYMENT_TARGET:-13.3}
usage="usage: $0 [--rom <path> --tla-rom <path>] [--version <GitHub release tag>] [--repository <owner/repo>] [--no-test]"
while [ $# -gt 0 ]; do
    case "$1" in
        --rom) rom=$2; shift 2 ;;
        --tla-rom) tla_rom=$2; shift 2 ;;
        --version) version=$2; shift 2 ;;
        --repository) repository=$2; shift 2 ;;
        --no-test) test_build=0; shift ;;
        *) echo "$usage" >&2; exit 2 ;;
    esac
done
fail() { echo "$1" >&2; exit 1; }
[ "$(uname -sm)" = "Darwin arm64" ] || fail "This script needs a Mac with Apple Silicon."
[[ "$version" =~ ^[A-Za-z0-9._-]+$ ]] || fail "Version may only contain letters, digits, '.', '-' and '_'."
[[ "$repository" =~ ^[A-Za-z0-9-]+/[A-Za-z0-9_.-]+$ ]] || fail "Repository must be a GitHub owner/repository name."
if [ -n "$rom$tla_rom" ]; then
    [ -f "$rom" ] && [ -f "$tla_rom" ] || fail "$usage"
    rom=$(cd "$(dirname "$rom")" && pwd)/$(basename "$rom")
    tla_rom=$(cd "$(dirname "$tla_rom")" && pwd)/$(basename "$tla_rom")
    "$python" -c 'import numpy' || fail "$python needs numpy to look for ROM bytes in the app."
fi
# Our own app beside upstream's: the owner of the release page names it.
app_id=io.github.$(printf '%s' "${repository%%/*}" | tr '[:upper:]' '[:lower:]').gsrecomp
for tool in cmake ninja; do command -v "$tool" >/dev/null || fail "Missing $tool."; done
assets=(launcher_logo.png cartridge_broken_seal.png cartridge_lost_age.png)
for asset in "${assets[@]}"; do [ -f "$root/assets/$asset" ] || fail "Missing assets/$asset."; done

# As in make_release_linux.sh: without it the launcher has no Send report.
report_host=${GSR_REPORT_HOST:-}
if [ -z "$report_host" ] && [ -f "$tbs/local/report_host.txt" ]; then
    report_host=$(head -n 1 "$tbs/local/report_host.txt" | tr -d '\r[:space:]')
fi
[ -n "$report_host" ] || echo "No local/report_host.txt: the launcher is built without Send report." >&2

jobs=${CMAKE_BUILD_PARALLEL_LEVEL:-$(sysctl -n hw.ncpu)}
tbs_build="$tbs/build/macos"
tla_build="$tla/build/macos"
code="$tbs_build/stand-in"
tla_code="$tla_build/stand-in"
sdl="$tbs/build/macos-sdl"
release="$root/Releases/macos"
app="$release/Golden Sun Recompiled.app"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# ---- 1. SDL2 and the stand-in game code -------------------------------------
sdl_version=2.32.10
sdl_sha256=5f5993c530f084535c65a6879e9b26ad441169b3e25d789d83287040a9ca5165
if [ ! -f "$sdl/done-$sdl_version-$MACOSX_DEPLOYMENT_TARGET" ]; then
    echo "Building SDL $sdl_version for macOS $MACOSX_DEPLOYMENT_TARGET"
    rm -rf "$sdl"
    mkdir -p "$sdl"
    curl -fsSL --retry 3 -o "$sdl/sdl.tar.gz" \
        "https://github.com/libsdl-org/SDL/releases/download/release-$sdl_version/SDL2-$sdl_version.tar.gz"
    echo "$sdl_sha256  $sdl/sdl.tar.gz" | shasum -a 256 -c - >/dev/null || fail "The SDL2 download is damaged."
    tar -xzf "$sdl/sdl.tar.gz" -C "$sdl"
    cmake -S "$sdl/SDL2-$sdl_version" -B "$sdl/build" -G Ninja -DCMAKE_BUILD_TYPE=Release \
        "-DCMAKE_INSTALL_PREFIX=$sdl/install" -DSDL_SHARED=ON -DSDL_STATIC=OFF -DSDL_TEST=OFF \
        "-DCMAKE_C_FLAGS=-ffile-prefix-map=$root=." "-DCMAKE_OBJC_FLAGS=-ffile-prefix-map=$root=." >/dev/null
    cmake --build "$sdl/build" --parallel "$jobs" --target install >/dev/null
    touch "$sdl/done-$sdl_version-$MACOSX_DEPLOYMENT_TARGET"
fi
"$python" "$root/scripts/stand_in_game_code.py" tbs "$code"
"$python" "$root/scripts/stand_in_game_code.py" tla "$tla_code"

# ---- 2. Engines, launcher, builders -----------------------------------------
common=(-G Ninja "-DGBARECOMP_ROOT=$engine" "-DGSR_RELEASE_VERSION=$version"
    "-DGSR_RELEASE_REPOSITORY=$repository" "-DGSR_REPORT_HOST=$report_host"
    "-DSDL2_INCLUDE_DIR=$sdl/install/include/SDL2" "-DSDL2_LIBRARY=$sdl/install/lib/libSDL2-2.0.0.dylib"
    -DGBARECOMP_SHIM_SOURCE_DIR=. "-DCMAKE_CXX_FLAGS=-ffile-prefix-map=$root=.")
cmake -S "$tbs" -B "$tbs_build" "${common[@]}" -DCMAKE_BUILD_TYPE=Release \
    "-DCMAKE_CXX_FLAGS_RELEASE=-O2 -DNDEBUG" "-DCMAKE_C_FLAGS_RELEASE=-O2 -DNDEBUG" \
    -DGSR_BUILD_LOCAL_RUNNER=ON -DGSR_SPLIT_GAME_CODE=ON -DGSR_GAME_CODE_OPT=-Og \
    "-DGSR_GAME_CODE_ROOT=$code" "-DGSR_GENERATED_DIR=$code/main" "-DGSR_OVERLAY_ROOT=$code" \
    "-DGSR_STAMPS_DIR=$code/stamps" -DGSR_ENABLE_LTO=ON -DGSR_DEBUG_SYMBOLS=OFF >/dev/null
cmake -S "$tla" -B "$tla_build" "${common[@]}" -DCMAKE_BUILD_TYPE=RelWithDebInfo \
    "-DCMAKE_CXX_FLAGS_RELWITHDEBINFO=-O2 -DNDEBUG" "-DCMAKE_C_FLAGS_RELWITHDEBINFO=-O2 -DNDEBUG" \
    "-DTLA_GENERATED_DIR=$tla_code/main" -DTLA_SPLIT_GAME_CODE=ON \
    -DTLA_GAME_CODE_OPT=-Og -DTLA_ENABLE_LTO=ON >/dev/null
echo "Building The Broken Seal and the launcher"
cmake --build "$tbs_build" --parallel "$jobs" \
    --target GoldenSunRecomp GoldenSunCollection gsr_builder gba_recompile
echo "Building The Lost Age"
cmake --build "$tla_build" --parallel "$jobs" --target TLARecomp tla_builder gba_recompile

# ---- 3. The app --------------------------------------------------------------
# Contents/Resources/collection has the layout of the other platforms'
# packages. The launcher copies it to the player's Library (launcher/mac_host.mm).
new="$work/Golden Sun Recompiled.app"
contents="$new/Contents"
collection="$contents/Resources/collection"
mkdir -p "$contents/MacOS" "$contents/Frameworks" "$collection/assets" \
    "$collection/Music" "$collection/licenses"
for asset in "${assets[@]}"; do cp "$root/assets/$asset" "$collection/assets/"; done
install -m 755 "$tbs_build/GoldenSunCollection" "$contents/MacOS/GoldenSunLauncher"
stage_game() {  # <folder> <release_builder_data name> <engine> <builder> <build folder>
    local out="$collection/games/$1"
    mkdir -p "$out/builder"
    install -m 755 "$3" "$out/"
    install -m 755 "$4" "$out/builder/gsr_builder"
    install -m 755 "$5/gbarecomp_build/gba_recompile" "$out/builder/"
    "$python" "$root/scripts/release_builder_data.py" "$collection" "$2"
    "$python" "$root/scripts/stage_release_headers.py" "$engine" "$out"
}
stage_game "The Broken Seal" broken-seal "$tbs_build/GoldenSunRecomp" "$tbs_build/gsr_builder" "$tbs_build"
stage_game "The Lost Age" lost-age "$tla_build/TLARecomp" "$tla_build/tla_builder" "$tla_build"

# SDL2, for the launcher and beside each engine.
sdl2=$(otool -L "$contents/MacOS/GoldenSunLauncher" | awk '/libSDL2/ { print $1 }')
[ -n "$sdl2" ] || fail "The launcher does not use SDL2."
libraries=("$work/libSDL2-2.0.0.dylib")
cp -L "$sdl/install/lib/libSDL2-2.0.0.dylib" "${libraries[0]}"
chmod u+w "${libraries[@]}"
for library in "${libraries[@]}"; do
    install_name_tool -id "@rpath/$(basename "$library")" "$library" 2>/dev/null
    codesign --force -s - "$library" 2>/dev/null
    cp "$library" "$contents/Frameworks/"
    for game in "$collection"/games/*; do cp "$library" "$game/"; done
done
programs=("$contents/MacOS/GoldenSunLauncher")
while IFS= read -r file; do programs+=("$file"); done < <(find "$collection/games" -type f -perm +111 ! -name '*.dylib')
for program in "${programs[@]}"; do
    strip -x "$program" 2>/dev/null
    install_name_tool -change "$sdl2" @rpath/libSDL2-2.0.0.dylib "$program" 2>/dev/null
    # CMake's own search path, to this computer's copy of SDL2.
    install_name_tool -delete_rpath "$sdl/install/lib" "$program" 2>/dev/null || true
done
install_name_tool -add_rpath @executable_path/../Frameworks "${programs[0]}" 2>/dev/null

# Notes and licenses, as in the other packages.
cp "$root/scripts/release/README.txt" "$collection/"
cp "$root/scripts/release/MUSIC_README.txt" "$collection/Music/README.txt"
cp "$engine/LICENSE" "$collection/licenses/ENGINE_LICENSE.txt"
cp "$engine/THIRD_PARTY_ATTRIBUTION.md" "$root"/licenses/*-OFL.txt "$collection/licenses/"
printf '%s\n' 'The engine is copyright Matthew Stan and uses the PolyForm Noncommercial License 1.0.0. See ENGINE_LICENSE.txt and THIRD_PARTY_ATTRIBUTION.md.' > "$collection/licenses/README.txt"
cat > "$collection/THIRD_PARTY_NOTICES.txt" <<'TXT'
Third-party software in this app
================================

The launcher and the in-game menus use Dear ImGui (MIT license,
https://github.com/ocornut/imgui). The engine plays music mod FLAC files with
dr_flac (public domain or MIT No Attribution, https://github.com/mackron/dr_libs).
SDL2 is included (zlib license, https://www.libsdl.org/).
TXT

# The icon: a plain square, which macOS rounds.
iconset="$work/AppIcon.iconset"
mkdir "$iconset"
for size in 16 32 128 256 512; do
    sips -z $size $size "$root/assets/app_icon.png" --out "$iconset/icon_${size}x${size}.png" >/dev/null
    sips -z $((size * 2)) $((size * 2)) "$root/assets/app_icon.png" --out "$iconset/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$iconset" -o "$contents/Resources/AppIcon.icns"

# The oldest macOS every part accepts.
minimum=$(for file in "${programs[@]}" "$contents"/Frameworks/*; do
    vtool -show-build "$file" | awk '/minos/ { print $2 }'; done | sort -V | tail -1)
[ "$minimum" = "$MACOSX_DEPLOYMENT_TARGET" ] || fail "Part of the app needs macOS $minimum, not $MACOSX_DEPLOYMENT_TARGET."
number=$(printf '%s' "$version" | sed -E 's/^[vV]//; s/[^0-9.].*$//')
cat > "$contents/Info.plist" <<XML
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>CFBundleName</key><string>Golden Sun Recompiled</string>
	<key>CFBundleDisplayName</key><string>Golden Sun Recompiled</string>
	<key>CFBundleIdentifier</key><string>$app_id</string>
	<key>CFBundleExecutable</key><string>GoldenSunLauncher</string>
	<key>CFBundleIconFile</key><string>AppIcon</string>
	<key>CFBundlePackageType</key><string>APPL</string>
	<key>CFBundleInfoDictionaryVersion</key><string>6.0</string>
	<key>CFBundleShortVersionString</key><string>${number:-0}</string>
	<key>CFBundleVersion</key><string>${number:-0}</string>
	<key>LSMinimumSystemVersion</key><string>$minimum</string>
	<key>LSApplicationCategoryType</key><string>public.app-category.role-playing-games</string>
	<key>NSHighResolutionCapable</key><true/>
	<key>NSBluetoothAlwaysUsageDescription</key><string>For wireless game controllers.</string>
</dict>
</plist>
XML

# Inside out. No hardened runtime: it refuses the game libraries built here.
for program in "${programs[@]:1}"; do codesign --force -s - "$program" 2>/dev/null; done
# Names this build: the launcher copies the files again when it changes.
(cd "$collection" && find . -type f | LC_ALL=C sort | tr '\n' '\0' | xargs -0 shasum -a 256) |
    shasum -a 256 | sed "s/ .*/ $version/" > "$work/package-id.txt"
mv "$work/package-id.txt" "$collection/"
codesign --force -s - "$new" 2>/dev/null
codesign --verify --deep --strict "$new"
for file in "${programs[@]}" "$contents"/Frameworks/*; do
    if otool -L "$file" | grep -E '^[[:space:]]+(/opt|/usr/local)'; then
        fail "$file still needs a library outside the app."
    fi
done

# ---- 4. Checks ---------------------------------------------------------------
for forbidden in 'libGoldenSunGame*' 'libTLAGame*' '*.gba' '*.sav' '*.state*' '*.ini' 'recompiled*.cpp' 'bios*.bin'; do
    hit=$(find "$new" -type f -iname "$forbidden" -print -quit)
    [ -z "$hit" ] || fail "Forbidden release file: $hit"
done
hit=$(grep -rlaF -e "$root" -e "$HOME/" "$new" | head -n 1 || true)
[ -z "$hit" ] || fail "This Mac's folder names are in $hit"
[ -z "$rom" ] || "$python" "$root/scripts/release_rom_scan.py" --rom "$rom" --rom "$tla_rom" "$new"
test_game() {  # <folder> <rom> <library>: with only the packaged files
    echo "Testing the packaged builder of $1"
    cp -R "$collection/games/$1" "$work/test"
    "$work/test/builder/gsr_builder" --rom "$2" | grep -E '^@(stage|error|done)' || true
    [ -f "$work/test/$3" ] || { cat "$work/test/builder/work/build-log.txt" >&2; fail "$1 did not build."; }
    rm -rf "$work/test"
}
if [ -n "$rom" ] && [ "$test_build" = 1 ]; then
    test_game "The Broken Seal" "$rom" libGoldenSunGame.dylib
    test_game "The Lost Age" "$tla_rom" libTLAGame.dylib
fi

# ---- 5. The download ----------------------------------------------------------
suffix=
[ "$version" = dev ] || suffix=-$version
archive="$release/GoldenSunRecompiled-macos-arm64$suffix-$(date +%Y-%m-%d).zip"
mkdir -p "$release"
rm -rf "$app" "$archive"
mv "$new" "$app"
# Without extended attributes: other unzip programs would write them as files
# inside the signed app.
# The notes beside the app: how to open it the first time has to be read before.
mkdir "$work/download"
cp -R "$app" "$work/download/"
cp "$root/scripts/release/README.txt" "$work/download/"
ditto -c -k --norsrc --noextattr --noqtn "$work/download" "$archive"
unzip -q "$archive" -d "$work/unzipped"
codesign --verify --deep --strict "$work/unzipped/$(basename "$app")"
cmp "$root/scripts/release/README.txt" "$work/unzipped/README.txt"
"$python" "$root/scripts/check_release_package.py" "$archive"
echo "App:      $app (macOS $minimum or newer)"
echo "Download: $archive ($(du -h "$archive" | cut -f1))"
