"""Builds what the tests run. Build folders stay inside the checkout under build/tests, which Git ignores."""
import hashlib
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
# The code under test: this checkout, or the older one that prove.py compares with.
ROOT = os.path.abspath(os.environ.get("GSR_TEST_SOURCE") or HERE + "/../..")
GAME = os.path.join(ROOT, "The Broken Seal")
LOST_AGE = os.path.join(ROOT, "The Lost Age")
OUT = os.path.join(GAME, "build", "tests")
TOOLS = os.path.join(OUT, "tools")
MAC, WINDOWS = sys.platform == "darwin", os.name == "nt"
EXE = ".exe" if WINDOWS else ""
ON = os.environ.get("GSR_TEST_ON", "")                      # "android": the games are built for it and run there (android.py)
# In Windows the engine is a DLL, and a small program of its own starts it (engine/src/runtime/player_main.cpp).
TARGETS = {"tbs": ("GoldenSunRecomp", "GoldenSunGame", *(["GoldenSunPlayer"] if WINDOWS else [])),
           "tla": ("TLARecomp", "TLAGame", *(["TLAPlayer"] if WINDOWS else []))}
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
        raise Unable("another run is going on in this checkout")
    return f


class Failed(Exception):
    pass


class Unable(Failed):
    """Not a fault of the code under test: something is missing or in the way. Exit code 3."""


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


def tools(name, *targets, folder=TOOLS):
    step(name, ["cmake", "--build", folder, "--parallel", JOBS, "--target", *targets])


def fingerprint(first, *paths):
    """One hash over a word and the contents of files and folders: did anything change that the translation depends on?"""
    key = hashlib.sha1(first.encode())
    for path in paths:
        files = [path] if os.path.isfile(path) else sorted(
            os.path.join(folder, n) for folder, _, names in os.walk(path) for n in names if not n.endswith(".pyc"))
        for name in files:
            with open(name, "rb") as f:
                key.update(f.read())
    return key.hexdigest()


class made:
    """Skips a costly step while its key is the same: `with made(stamp, key) as old: if not old: ...`"""
    def __init__(self, stamp, key):
        self.stamp, self.key = stamp, key

    def __enter__(self):
        old = os.path.exists(self.stamp) and open(self.stamp).read() == self.key
        if not old and os.path.exists(self.stamp):          # first, or a failure would leave it vouching for nothing
            os.remove(self.stamp)
        return old

    def __exit__(self, failed, *_):
        if not failed:
            with open(self.stamp, "w") as f:
                f.write(self.key)


def game(which, rom):
    """The game's program, built from a ROM."""
    with open(rom, "rb") as f:
        sha = hashlib.sha1(f.read()).hexdigest()
    configure_tools()
    tools("rom-tools", "gsr_builder", "gba_recompile")
    return (broken_seal if which == "tbs" else lost_age)(os.path.abspath(rom), sha)


# Checks every memory access and calculation of our own code; the translated game code is left as it is, because it only reaches
# the console's memory through our code.
SAFE = "-fsanitize=address,undefined -fno-omit-frame-pointer -g1 -O1"
if not MAC:                                                 # GCC's checks of global tables do not link with inline functions' own
    SAFE += " --param asan-globals=0"


def safe(which, rom):
    """The game's program with AddressSanitizer and UBSan, in a build folder of its own beside the ordinary one."""
    if ON:                                                  # it would build and play this computer's, and report the phone
        raise Unable("the build that checks memory is not made for Android: leave out --safe")
    game(which, rom)
    name, source, out = ("GSR", GAME, OUT) if which == "tbs" else ("TLA", LOST_AGE, os.path.join(LOST_AGE, "build", "tests"))
    folder, plain = os.path.join(out, "safe"), os.path.join(out, "game")
    if not os.path.exists(os.path.join(folder, "CMakeCache.txt")):
        with open(os.path.join(plain, "CMakeCache.txt"), encoding="utf-8") as f:
            given = [l.strip() for l in f if l.startswith(("GSR_", "TLA_", "GBARECOMP_ROOT")) and "_DIR-ADVANCED" not in l and ":INTERNAL" not in l
                     and ":STATIC" not in l]
        step("safe-configure-" + which, ["cmake", "-S", source, "-B", folder, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Debug",
                                         *("-D" + g for g in given), f"-DCMAKE_CXX_FLAGS={SAFE}", f"-DCMAKE_C_FLAGS={SAFE}",
                                         f"-D{name}_GAME_CODE_OPT=-Og;-fno-sanitize=all"])
    targets = TARGETS[which]
    step("safe-build-" + which, ["cmake", "--build", folder, "--parallel", JOBS, "--target", *targets])
    return os.path.join(folder, targets[0] + EXE)


def work():
    """Where evidence and reports of the checks go."""
    return os.path.join(OUT, "work" + ("-" + ON if ON else ""))


def built(which):
    """Where the last build of a game's program is."""
    folder = os.path.join(OUT if which == "tbs" else os.path.join(LOST_AGE, "build", "tests"), ON or "game")
    return os.path.join(folder, ("GoldenSunRecomp" if which == "tbs" else "TLARecomp") + EXE)


def finish(which, rom, configure, targets):
    """Compiles a translated game, for this computer or for Android. Returns the program that starts it."""
    folder = os.path.dirname(built(which))
    name = {"tbs": "game", "tla": "lost-age"}[which] + ("-" + ON if ON else "")
    if ON:
        import android
        configure = configure + android.options()
    step(name + "-configure", [*configure, "-B", folder])
    step(name + "-build", ["cmake", "--build", folder, "--parallel", JOBS, "--target", *targets])
    if WINDOWS and os.environ.get("GSR_TEST_OPENGL"):       # a Windows without a graphics card: windows.py
        for name in ("opengl32.dll", "libgallium_wgl.dll"):
            shutil.copy(os.path.join(os.environ["GSR_TEST_OPENGL"], name), folder)
    return android.program(which, folder, rom) if ON else built(which)


def broken_seal(rom, sha):
    """By the steps of scripts/build_linux.sh."""
    work, corpus = (os.path.join(OUT, n) for n in ("generate", "corpus"))
    builder, recompiler = os.path.join(TOOLS, "gsr_builder" + EXE), os.path.join(TOOLS, "gbarecomp_build", "gba_recompile" + EXE)
    config, timing = os.path.join(GAME, "config"), os.path.join(ROOT, "scripts", "block_timing.py")
    with made(os.path.join(OUT, "corpus.key"), fingerprint(sha, builder, recompiler, timing, config)) as old:
        if not old:
            shutil.rmtree(corpus, ignore_errors=True)
            step("game-translate", [builder, "--rom", rom, "--data", config, "--work", work, "--recompiler", recompiler,
                                    "--engine", TOOLS, "--toolchain", os.environ.get("GSR_TEST_TOOLCHAIN", "/usr"),
                                    "--generate-only", "--jobs", JOBS])
            step("game-timing", [sys.executable, timing, os.path.join(work, "gen"), corpus])
            shutil.rmtree(work, ignore_errors=True)         # half a gigabyte that is not read again
    configure = ["cmake", "-S", GAME, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
                 "-UGSR_TRANSIENT_*_DIR", "-UGSR_SYNTH_*_DIR", "-DGSR_BUILD_LOCAL_RUNNER=ON",
                 "-DGSR_SPLIT_GAME_CODE=ON", "-DGSR_ENABLE_LTO=OFF", "-DGSR_GAME_CODE_OPT=-Og",
                 f"-DGSR_GAME_CODE_ROOT={corpus}", f"-DGSR_GENERATED_DIR={corpus}/main",
                 f"-DGSR_OVERLAY_ROOT={corpus}", f"-DGSR_STAMPS_DIR={corpus}/stamps", f"-DGSR_GAME_ROM_SHA1={sha}"]
    return finish("tbs", rom, configure, TARGETS["tbs"])


def python_with(*modules, folder="python"):
    """A Python that has these modules: this one, or one in the build folder that gets them from PyPI once."""
    if subprocess.run([sys.executable, "-c", "import " + ",".join(modules)], capture_output=True).returncode == 0:
        return sys.executable
    # Beside the checkout's other test builds, so that the code before and after a fix share it.
    folder = os.path.join(os.path.abspath(HERE + "/../.."), "The Broken Seal", "build", "tests", folder)
    python = os.path.join(folder, *(("Scripts", "python.exe") if os.path.isdir(folder + "/Scripts") else ("bin", "python3")))
    if not os.path.exists(python) or subprocess.run([python, "-c", "import " + ",".join(modules)], capture_output=True).returncode:
        step("python", [sys.executable, "-m", "venv", "--clear", folder])
        python = os.path.join(folder, *(("Scripts", "python.exe") if os.path.isdir(folder + "/Scripts") else ("bin", "python3")))
        step("python-modules", [python, "-m", "pip", "install", "-q", "--disable-pip-version-check", *modules])
    return python


def memory_gib():
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30
    except (AttributeError, ValueError, OSError):
        return 16


def lost_age(rom, sha):
    """By the steps of The Lost Age/scripts/tla_build.sh. The translator only writes below local/, which Git ignores."""
    out, work = os.path.join(LOST_AGE, "build", "tests"), os.path.join(LOST_AGE, "local", "tests")
    corpus = os.path.join(out, "corpus")
    recompiler, timing = os.path.join(TOOLS, "gbarecomp_build", "gba_recompile" + EXE), os.path.join(ROOT, "scripts", "block_timing.py")
    os.makedirs(out, exist_ok=True)
    key = fingerprint(sha, recompiler, timing, os.path.join(ROOT, "scripts", "slim_corpus.py"),
                      os.path.join(LOST_AGE, "config"), os.path.join(LOST_AGE, "tools"))
    with made(os.path.join(out, "corpus.key"), key) as old:
        if not old:
            shutil.rmtree(corpus, ignore_errors=True)
            step("lost-age-translate", [python_with("unicorn", "capstone"), os.path.join(LOST_AGE, "tools", "tla_recompile.py"),
                                        "--rom", rom, "--recompile", recompiler, "--out", work,
                                        "--cache", os.path.join(out, "cache")])
            for part in ("main", "reloc"):
                step("lost-age-timing-" + part, [sys.executable, timing, os.path.join(work, part), os.path.join(corpus, part)])
            shutil.rmtree(work, ignore_errors=True)
    # Its largest files need 1.3 GiB each to compile (measured upstream, see tla_build.sh).
    heavy = str(max(1, min(int(JOBS), int(memory_gib() * 0.9 / 1.3))))
    configure = ["cmake", "-S", LOST_AGE, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=RelWithDebInfo",
                 f"-DGBARECOMP_ROOT={ROOT}/engine", f"-DTLA_GENERATED_DIR={corpus}/main",
                 f"-DTLA_GAME_ROM_SHA1={sha}", f"-DTLA_GAME_CODE_COMPILE_JOBS={heavy}",
                 "-DTLA_SPLIT_GAME_CODE=ON", "-DTLA_ENABLE_LTO=OFF"]
    return finish("tla", rom, configure, TARGETS["tla"])
