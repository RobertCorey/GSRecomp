"""Builds what the tests run. Build folders stay inside the checkout under build/tests, which Git ignores."""
import hashlib
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.abspath(os.path.dirname(os.path.abspath(__file__)) + "/../..")
GAME = os.path.join(ROOT, "The Broken Seal")
OUT = os.path.join(GAME, "build", "tests")
TOOLS = os.path.join(OUT, "tools")
MAC, WINDOWS = sys.platform == "darwin", os.name == "nt"
EXE = ".exe" if WINDOWS else ""
JOBS = os.environ.get("GSR_TEST_JOBS") or str(max(1, (os.cpu_count() or 4) - 2))
# jsmolka/gba-tests, MIT licence: small public GBA programs that check a processor.
GBA_TESTS = "https://github.com/jsmolka/gba-tests.git", "a7113b67e63f83a9b321696ddd7042ccfad6c881"


def lock():
    """One run at a time in a checkout: they share the build folders. Held until the program ends."""
    os.makedirs(OUT, exist_ok=True)
    f = open(os.path.join(OUT, "run.lock"), "w")
    try:
        if WINDOWS:
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise Failed("another run is going on in this checkout")
    return f


class Failed(Exception):
    pass


def step(name, command, **more):
    """Runs one build step with its output in a log file. Raises Failed with the log's telling lines."""
    os.makedirs(OUT, exist_ok=True)
    log, start = os.path.join(OUT, name + ".log"), time.time()
    with open(log, "w", encoding="utf-8", errors="replace") as f:
        try:
            code = subprocess.run(command, stdout=f, stderr=subprocess.STDOUT, **more).returncode
        except OSError as e:
            raise Failed(f"{name}: {e}")
    print(f"  {name}: {'ok' if code == 0 else 'FAILED'}, {time.time() - start:.0f} s", flush=True)
    if code:
        with open(log, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
        telling = [l for l in lines if ("error" in l.lower() or "FAILED" in l or "undefined" in l.lower()) and "warning" not in l.lower()][:12]
        telling = telling or lines[-12:]
        raise Failed(f"{name} failed, whole log in {log}\n    " + "\n    ".join(l[:300] for l in telling))


def gba_tests():
    """Fetches the public test programs once, to where engine/CMakeLists.txt looks for them (ignored by Git)."""
    suite = os.path.join(ROOT, "engine", "third_party", "gba_suite")
    if all(os.path.exists(os.path.join(suite, n, n + ".gba")) for n in ("arm", "thumb")):
        return
    url, commit = GBA_TESTS
    os.makedirs(suite, exist_ok=True)
    for i, command in enumerate((["init", "-q"], ["fetch", "-q", "--depth", "1", url, commit], ["checkout", "-q", "FETCH_HEAD"])):
        step(f"gba-tests-{i + 1}", ["git", "-C", suite, *command])


def configure_tools():
    """The engine, its tests, the launcher and the ROM tools: nothing here needs a ROM."""
    step("tools-configure", ["cmake", "-S", GAME, "-B", TOOLS, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
                             "-DGSR_BUILD_LOCAL_RUNNER=OFF", "-DGSR_BUILD_DESKTOP_TOOLS=ON", "-DGSR_ENABLE_LTO=OFF"])


def tools(name, *targets):
    step(name, ["cmake", "--build", TOOLS, "--parallel", JOBS, "--target", *targets])


def game(rom):
    """The Broken Seal from a ROM, by the steps of scripts/build_linux.sh. Returns the program."""
    with open(rom, "rb") as f:
        sha = hashlib.sha1(f.read()).hexdigest()
    configure_tools()
    tools("rom-tools", "gsr_builder", "gba_recompile")
    work, corpus, build = (os.path.join(OUT, n) for n in ("generate", "corpus", "game"))
    # Translate again when the ROM, the settings or the translator changed.
    key = hashlib.sha1(sha.encode())
    sources = [os.path.join(TOOLS, "gsr_builder" + EXE), os.path.join(TOOLS, "gbarecomp_build", "gba_recompile" + EXE),
               os.path.join(ROOT, "scripts", "block_timing.py")]
    for folder, _, files in sorted(os.walk(os.path.join(GAME, "config"))):
        sources += [os.path.join(folder, n) for n in sorted(files)]
    for path in sources:
        with open(path, "rb") as f:
            key.update(f.read())
    key, stamp = key.hexdigest(), os.path.join(OUT, "corpus.key")
    if not os.path.exists(stamp) or open(stamp).read() != key:
        if os.path.exists(stamp):                           # first, or a failure below would leave it vouching for nothing
            os.remove(stamp)
        shutil.rmtree(corpus, ignore_errors=True)
        compiler = os.environ.get("GSR_TEST_TOOLCHAIN", "/usr")
        step("game-translate", [sources[0], "--rom", rom, "--data", os.path.join(GAME, "config"), "--work", work,
                                "--recompiler", sources[1], "--engine", TOOLS, "--toolchain", compiler,
                                "--generate-only", "--jobs", JOBS])
        step("game-timing", [sys.executable, sources[2], os.path.join(work, "gen"), corpus])
        with open(stamp, "w") as f:
            f.write(key)
    step("game-configure", ["cmake", "-S", GAME, "-B", build, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
                            "-UGSR_TRANSIENT_*_DIR", "-UGSR_SYNTH_*_DIR", "-DGSR_BUILD_LOCAL_RUNNER=ON",
                            "-DGSR_SPLIT_GAME_CODE=ON", "-DGSR_ENABLE_LTO=OFF", "-DGSR_GAME_CODE_OPT=-Og",
                            f"-DGSR_GAME_CODE_ROOT={corpus}", f"-DGSR_GENERATED_DIR={corpus}/main",
                            f"-DGSR_OVERLAY_ROOT={corpus}", f"-DGSR_STAMPS_DIR={corpus}/stamps",
                            f"-DGSR_GAME_ROM_SHA1={sha}"])
    step("game-build", ["cmake", "--build", build, "--parallel", JOBS, "--target", "GoldenSunRecomp", "GoldenSunGame"])
    return os.path.join(build, "GoldenSunRecomp" + EXE)
