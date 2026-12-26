"""What this computer needs to build and test, what it has, and the command that gets the rest."""
import os
import re
import shutil
import subprocess
import sys

import build

GET = {"mac": dict(cmake="brew install cmake", ninja="brew install ninja", compiler="xcode-select --install", sdl="brew install sdl2",
                   git="xcode-select --install"),
       "linux": dict(cmake="sudo apt install cmake", ninja="sudo apt install ninja-build", git="sudo apt install git", zlib="sudo apt install zlib1g-dev",
                     compiler="sudo add-apt-repository ppa:ubuntu-toolchain-r/test && sudo apt install gcc-15 g++-15, then export CC=gcc-15 CXX=g++-15",
                     sdl="sudo apt install libsdl2-dev libgl-dev", xvfb="sudo apt install xvfb"),
       "windows": {k: "in the MSYS2 MINGW64 shell: pacman -S " + v for k, v in dict(
           cmake="mingw-w64-x86_64-cmake", ninja="mingw-w64-x86_64-ninja", compiler="mingw-w64-x86_64-gcc", git="git",
           sdl="mingw-w64-x86_64-SDL2 mingw-w64-x86_64-zlib").items()}}


def says(*command):
    try:
        r = subprocess.run(command, capture_output=True, text=True, timeout=30)
        return (r.stdout + r.stderr).strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def main(argv):
    import run
    system = "mac" if build.MAC else "windows" if build.WINDOWS else "linux"
    get, missing = GET[system], []

    def line(ok, name, found, how="", needed=True):
        print(f"{'ok  ' if ok else 'NEED' if needed else 'note'} {name}: {found}" + (f"\n       {how}" if how and not ok else ""))
        if not ok and needed:
            missing.append(name)
    line(sys.version_info >= (3, 10), "Python", sys.version.split()[0] + " (3.10 or newer)", "install a newer Python")
    for name, key in (("git", "git"), ("cmake", "cmake"), ("ninja", "ninja")):
        v = says(name, "--version")
        line(bool(v), name, v.splitlines()[0] if v else "missing", get[key])
    cxx = os.environ.get("CXX") or ("c++" if system != "windows" else "g++")
    first = (says(cxx, "--version") or "missing").splitlines()[0]
    # Tried, not judged by its number: the engine is C++20, and the Linux and Windows builds are made with GCC 15.
    line(first != "missing", "C++ compiler", first, get["compiler"])
    if system != "mac" and first != "missing":
        n = re.search(r"(\d+)\.\d+", first)
        line("clang" in first or bool(n) and int(n[1]) >= 15, "GCC 15", "it is " + first, get["compiler"], needed=False)
    v = says("pkg-config", "--modversion", "sdl2") or says("sdl2-config", "--version")
    line(bool(v), "SDL2", v or "not found by pkg-config or sdl2-config", get["sdl"])
    if system == "linux":
        shown = os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")
        line(bool(shown or shutil.which("Xvfb")), "a screen, or Xvfb in its place", shown or shutil.which("Xvfb") or "neither", get["xvfb"])
    free = shutil.disk_usage(build.ROOT).free / 2 ** 30
    line(free > 5, "disk", f"{free:.0f} GiB free (3 for both games' tests, 3 more for `prove`)", "make room; `run.py prove --clean` frees its part", needed=False)
    line(build.memory_gib() > 7.5, "memory", f"{build.memory_gib():.0f} GiB", "slow with less than 8: set GSR_TEST_JOBS=2", needed=False)
    line(bool(shutil.which("docker")), "Docker", shutil.which("docker") or "not there; only for `run.py linux`", needed=False)
    found = run.roms()
    for which, name in run.NAMES.items():
        rom = found.get(which)
        text = "none found; `engine` needs none" if not rom else ("" if run.sha1(rom) == run.TESTED[which] else "another version than the tests were written with: ") + rom
        line(bool(rom), f"ROM of {name}", text, "your own dump in the checkout's ROMs folder, or --rom FILE, or GSR_TEST_ROM", needed=False)
    print("Ready: run.py " + ("game" if found else "engine") if not missing else "Still needed: " + ", ".join(missing))
    return 3 if missing else 0
