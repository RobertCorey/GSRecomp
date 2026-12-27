"""The same tests on Android, on an emulator or a phone on a cable: the code the app ships, built for it here.

  run.py android engine | game | play | prove ...       as without `android`; the engine and the game run on Android, the test here
  run.py android app                          leaving the installed app and coming back to it (android_app.py)
  run.py android doctor                       what this computer has and still needs for it
  run.py android setup                        gets the build tools, the system image, SDL's source and the phone's compiler, and makes the emulator
  run.py android stop                         turns the emulator off
  run.py android clean                        deletes the emulator, SDL's source and this checkout's builds for Android

It needs Google's command line tools (Mac: `brew install --cask android-commandlinetools`) and a Java. The app is for 64-bit ARM only,
and so is this: the emulator runs on a Mac with an Apple processor or on ARM Linux, other computers need a phone. A phone is used when
it is the only device there, or named by ANDROID_SERIAL; it needs USB debugging and nothing is installed on it. ROMs, saves and the
built games are copied to its /data/local/tmp/gsrecomp, which only `adb` can read; `clean` empties that too.

What it does not show, but for `app`: the app itself, its Java half, touch and the building of a game on the phone."""
import glob
import hashlib
import io
import os
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile

import build

NAME, PORT = "gsrecomp-test", 5580
THERE = "/data/local/tmp/gsrecomp"
NDK_VERSION = "29.0.14206865"                               # scripts/android/build_apk.py
SDL = "SDL2-2.32.10"
SDL_URL = f"https://github.com/libsdl-org/SDL/releases/download/release-2.32.10/{SDL}.tar.gz"
SDL_SHA256 = "5f5993c530f084535c65a6879e9b26ad441169b3e25d789d83287040a9ca5165"
# The app of upstream's release, for one thing in it: the compiler with which the games compile code on the phone while they play.
APP_URL = "https://github.com/Shmargus/GSRecomp/releases/download/0.9.6/GoldenSunRecompiled-0.9.6-android.apk"
APP_SHA256 = "4deadc05c07c027cbbdf92d980fb9bdddbc9bf31e80b1bc91a9b2c234dd653b5"
IMAGE = "system-images;android-34;{};arm64-v8a"
KINDS = "google_apis_playstore", "google_apis", "default"   # the first that is there; else the last is fetched
FOLDER = os.environ.get("GSR_TEST_ANDROID") or os.path.expanduser("~/.cache/gsrecomp-test-android")
TOOLCHAIN = os.path.join(FOLDER, "toolchain.tar")


def sdk():
    for path in (os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT"), "~/Library/Android/sdk", "~/Android/Sdk",
                 "/opt/homebrew/share/android-commandlinetools", "/usr/local/share/android-commandlinetools"):
        if path and glob.glob(os.path.expanduser(path) + "/cmdline-tools/*/bin/sdkmanager"):
            return os.path.expanduser(path)
    raise build.Unable("Google's command line tools are not there. Mac: brew install --cask android-commandlinetools\n"
                       "    Else: developer.android.com/studio#command-line-tools-only, and name the folder in ANDROID_HOME")


def ndk():
    return os.path.join(sdk(), "ndk", NDK_VERSION)


def compiler():
    found = glob.glob(ndk() + "/toolchains/llvm/prebuilt/*/bin/clang++")
    if not found:
        raise build.Unable("Android's compiler is not there: run.py android setup")
    return found[0]


def sdl():
    return os.environ.get("GSR_ANDROID_SDL2_DIR") or os.path.join(FOLDER, SDL)


def adb_program():
    path = os.path.join(sdk(), "platform-tools", "adb")
    return path if os.path.exists(path) else "adb"


def adb(*args, **more):
    """Any adb command for the device in use. Raises when it fails."""
    r = subprocess.run([adb_program(), *args], capture_output=True, **more)
    if r.returncode:
        raise build.Failed(f"adb {' '.join(args)[:120]}: {(r.stderr or r.stdout).decode(errors='replace').strip()[-400:]}")
    return r.stdout


def shell(command):
    return adb("shell", command).decode(errors="replace").strip()


def devices():
    lines = adb("devices").decode().splitlines()[1:]
    return [l.split()[0] for l in lines if l.endswith("\tdevice")]


def tool(name):
    return sorted(glob.glob(f"{sdk()}/cmdline-tools/*/bin/{name}"))[-1]


def emulator_there():
    return os.path.exists(os.path.expanduser(f"~/.android/avd/{NAME}.ini"))


def image():
    """The system image that is there already, or None."""
    return next((IMAGE.format(k) for k in KINDS if os.path.isdir(os.path.join(sdk(), *IMAGE.format(k).split(";")))), None)


def fetch(url, sha):
    os.makedirs(FOLDER, exist_ok=True)
    path = os.path.join(FOLDER, url.split("/")[-1])
    with urllib.request.urlopen(url) as r, open(path, "wb") as f:
        shutil.copyfileobj(r, f)
    with open(path, "rb") as f:
        if hashlib.sha256(f.read()).hexdigest() != sha:
            raise build.Unable(f"{path} is not the file that was expected")
    return path


def add(archive, name, data, mode):
    info = tarfile.TarInfo(name)
    info.size, info.mode = len(data), mode
    archive.addfile(info, io.BytesIO(data))


def setup():
    wanted = [p for p, there in ((f"ndk;{NDK_VERSION}", ndk()), ("platform-tools", sdk() + "/platform-tools"), ("emulator", sdk() + "/emulator"))
              if not os.path.isdir(there)] + ([] if image() else [IMAGE.format(KINDS[-1])])
    if wanted:                                              # asks about Google's licences itself, if they are not accepted yet
        print("  fetching " + ", ".join(wanted), flush=True)
        if subprocess.run([tool("sdkmanager"), *wanted], stdout=subprocess.DEVNULL if sys.stdin is None else None).returncode:
            raise build.Unable("sdkmanager could not fetch them")
    if not os.path.exists(TOOLCHAIN):
        print("  fetching the phone's compiler", flush=True)
        archive = fetch(APP_URL, APP_SHA256)
        with zipfile.ZipFile(archive) as app, zipfile.ZipFile(io.BytesIO(app.read("assets/payload.zip"))) as payload, \
                tarfile.open(TOOLCHAIN + ".part", "w") as t:
            for name in (n for n in payload.namelist() if n.startswith("toolchain/") and not n.endswith("/")):
                add(t, name, payload.read(name), 0o644)
            add(t, "toolchain/llvm", app.read("lib/arm64-v8a/libllvm.so"), 0o755)
        os.replace(TOOLCHAIN + ".part", TOOLCHAIN)
        os.remove(archive)
    if not os.path.isdir(sdl()):
        print("  fetching SDL's source", flush=True)
        archive = fetch(SDL_URL, SDL_SHA256)
        with tarfile.open(archive) as t:
            t.extractall(FOLDER, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
        os.remove(archive)
    if not emulator_there():
        r = subprocess.run([tool("avdmanager"), "create", "avd", "-n", NAME, "-k", image()], input=b"no\n", capture_output=True)
        if r.returncode:
            raise build.Unable("the emulator could not be made: " + r.stderr.decode(errors="replace")[-600:])
        path = os.path.expanduser(f"~/.android/avd/{NAME}.avd/config.ini")
        own = {"hw.cpu.ncore": "6", "disk.dataPartition.size": "3G", "sdcard.size": "16M"}
        with open(path) as f:
            lines = [l for l in f if l.split("=")[0].strip() not in own]
        with open(path, "w") as f:
            f.writelines(lines + [f"{k}={v}\n" for k, v in own.items()])


def up():
    """A device that answers: the named one, the only phone there, or our emulator, started without a window. Its name is left in
    ANDROID_SERIAL, where adb looks."""
    ours = f"emulator-{PORT}"
    if not os.environ.get("ANDROID_SERIAL"):
        there = devices()
        phones = [d for d in there if not d.startswith("emulator-")]
        os.environ["ANDROID_SERIAL"] = ours if ours in there or len(phones) != 1 else phones[0]
    name = os.environ["ANDROID_SERIAL"]
    if name not in devices():
        if name != ours:
            raise build.Unable(f"the device {name} is not there: `adb devices` lists them")
        if not emulator_there():
            raise build.Unable("there is no emulator yet: run.py android setup")
        print("  starting the emulator", flush=True)
        os.makedirs(FOLDER, exist_ok=True)
        with open(os.path.join(FOLDER, "emulator.log"), "w") as log:
            subprocess.Popen([os.path.join(sdk(), "emulator", "emulator"), "-avd", NAME, "-port", str(PORT), "-no-window", "-no-audio",
                              "-no-boot-anim", "-no-snapshot", "-memory", "4096", "-gpu", "host" if build.MAC else "auto"],
                             stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    end = time.time() + 240
    while time.time() < end:
        try:
            if shell("getprop sys.boot_completed") == "1":
                if shell("getprop ro.product.cpu.abi") != "arm64-v8a":
                    raise build.Unable(f"{name} has no 64-bit ARM processor, which the app needs")  # what games left that were stopped the hard way goes
                shell(f"find {THERE}/run -mindepth 1 -maxdepth 1 -mmin +600 -exec rm -rf {{}} + 2>/dev/null; true")
                return
        except build.Unable:
            raise
        except build.Failed:
            pass
        time.sleep(1)
    raise build.Unable(f"{name} did not start in four minutes; see {FOLDER}/emulator.log")


def send(path, there):
    """Copies a file that is not there yet with this content, and returns where it is."""
    with open(path, "rb") as f:
        key = hashlib.sha1(f.read()).hexdigest()
    if shell(f"cat '{there}.sha1' 2>/dev/null; true") != key:
        adb("shell", f"mkdir -p '{os.path.dirname(there)}'; rm -f '{there}.sha1'")
        adb("push", path, there)
        shell(f"echo {key} > '{there}.sha1'")
    return there


def compiler_there(include):
    """What the game compiles with while it plays: the compiler, and this checkout's headers, as in the app."""
    if not os.path.exists(TOOLCHAIN):
        raise build.Unable("the phone's compiler is not there: run.py android setup")
    old = shell(f"cat {THERE}/toolchain.tar.sha1 2>/dev/null; true")
    send(TOOLCHAIN, f"{THERE}/toolchain.tar")
    if shell(f"cat {THERE}/toolchain.tar.sha1") != old:
        shell(f"cd {THERE} && rm -rf toolchain && tar xf toolchain.tar && : > toolchain.tar")
    sys.path.insert(0, os.path.join(build.ROOT, "scripts"))
    from stage_release_headers import HEADERS
    shell(f"mkdir -p {include}")
    adb("push", *(os.path.join(build.ROOT, "engine", h) for hs in HEADERS.values() for h in hs), include + "/")


def engine():
    """Builds the engine and its tests for Android. ctest then starts each through android_test.py. Returns the build folder."""
    folder, makers = os.path.join(build.OUT, "tools-android"), ("gba_recompile", "gen_codegen_tests")
    build.configure_tools()
    build.tools("makers", *makers)
    build.step("engine-android-configure", [
        "cmake", "-S", build.GAME, "-B", folder, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release", "-DGSR_BUILD_LOCAL_RUNNER=OFF",
        "-DGSR_BUILD_DESKTOP_TOOLS=ON", "-DGSR_ENABLE_LTO=OFF", *options(),
        # The code for phones that shows the picture names functions that only a game's own library has. No test draws.
        "-DCMAKE_EXE_LINKER_FLAGS=-Wl,--unresolved-symbols=ignore-all",
        f"-DCMAKE_CROSSCOMPILING_EMULATOR={sys.executable};{build.HERE}/android_test.py"])
    # Two of its programs write code for the tests and cannot run here: this computer's take their place, and write the same.
    build.step("makers-android", ["cmake", "--build", folder, "--parallel", build.JOBS, "--target", *makers])
    for name in makers:
        path = os.path.join(folder, "gbarecomp_build", name)
        when = os.stat(path)
        shutil.copy(os.path.join(build.TOOLS, "gbarecomp_build", name), path)
        os.utime(path, ns=(when.st_atime_ns, when.st_mtime_ns))     # with another time, Ninja would make it again
    shell(f"rm -rf {THERE}/engine; mkdir -p {THERE}/engine")
    compiler_there(f"{THERE}/engine/include")
    build.step("sdl-android", ["cmake", "--build", folder, "--parallel", build.JOBS, "--target", "SDL2"])
    adb("push", glob.glob(ndk() + "/toolchains/llvm/prebuilt/*/sysroot/usr/lib/aarch64-linux-android/libc++_shared.so")[0],
        os.path.join(folder, "gbarecomp_build", "sdl2_build", "libSDL2.so"), f"{THERE}/engine/")
    return folder


def program(which, folder, rom):
    """Puts a built game on the device, and makes the program here that stands for it (android_game.py)."""
    exe, library, engine, base = (("GoldenSunRecomp", "libGoldenSunGame.so", "libgs_engine.so", "gbarecomp_build") if which == "tbs"
                                  else ("TLARecomp", "libTLAGame.so", "libtla_engine.so", "gbarecomp_build"))
    clang, runner = compiler(), os.path.join(folder, "gsr_run")
    build.step("android-runner", [clang, "--target=aarch64-linux-android28", "-O2", "-Wall", "-rdynamic", f"-I{sdl()}/include",
                                  os.path.join(build.HERE, "android_run.cpp"), "-o", runner, f"-L{folder}/{base}/sdl2_build", "-lSDL2", "-lEGL"])
    # Two checkouts, or the code before and after a fix, stay apart.
    there = f"{THERE}/{hashlib.sha1(folder.encode()).hexdigest()[:10]}"
    strip = os.path.join(os.path.dirname(clang), "llvm-strip")
    os.makedirs(folder + "/stripped", exist_ok=True)
    runtime = glob.glob(ndk() + "/toolchains/llvm/prebuilt/*/sysroot/usr/lib/aarch64-linux-android/libc++_shared.so")[0]
    for path in (runner, *(os.path.join(folder, n) for n in (library, engine)), f"{folder}/{base}/sdl2_build/libSDL2.so", runtime):
        small = os.path.join(folder, "stripped", os.path.basename(path))
        subprocess.run([strip, "--strip-unneeded", "-o", small, path], check=True)
        send(small, f"{there}/{os.path.basename(path)}")
    shell(f"chmod 755 {there}/gsr_run")
    compiler_there(f"{there}/include")
    with open(rom, "rb") as f:
        rom_there = send(rom, f"{THERE}/roms/{hashlib.sha1(f.read()).hexdigest()}.gba")
    path = os.path.join(folder, exe)
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {build.HERE!r})\nsys.dont_write_bytecode = True\nimport android_game\n"
                f"android_game.main({os.environ['ANDROID_SERIAL']!r}, {there!r}, {library!r}, {os.path.abspath(rom)!r}, {rom_there!r})\n")
    os.chmod(path, 0o755)
    return path


def options():
    """What scripts/android/build_apk.py gives CMake."""
    return [f"-DCMAKE_TOOLCHAIN_FILE={ndk()}/build/cmake/android.toolchain.cmake", "-DANDROID_ABI=arm64-v8a",
            "-DANDROID_PLATFORM=android-28", "-DANDROID_STL=c++_shared", f"-DGSR_ANDROID_SDL2_DIR={sdl()}"]


def doctor():
    missing = []
    for name, find in (("command line tools", sdk), ("compiler", compiler), ("system image", lambda: image() or ""),
                       ("SDL's source", lambda: sdl() if os.path.isdir(sdl()) else ""),
                       ("the phone's compiler", lambda: TOOLCHAIN if os.path.exists(TOOLCHAIN) else ""), ("emulator", lambda: NAME if emulator_there() else ""),
                       ("devices", lambda: ", ".join(devices()) or "none running; one is started when it is needed")):
        try:
            found = find()
        except build.Failed as e:
            found, name = "", f"{name}: {e}"
        print(f"{'ok  ' if found else 'NEED'} {name}" + (f": {found}" if found else ""))
        missing += [] if found else [name]
    print("Still needed: run.py android setup" if missing else "Ready: run.py android game")
    return 3 if missing else 0


def main(argv):
    import run
    if not argv or argv[0] not in ("engine", "game", "full", "play", "prove", "diverge", "hunt", "fuzz", "original", "app", "doctor", "setup", "stop", "clean"):
        print(__doc__)
        return 0 if argv and argv[0] in ("-h", "--help") else 3
    if build.WINDOWS:
        raise build.Unable("this part runs on a Mac or Linux")
    if argv[0] == "doctor":
        return doctor()
    if argv[0] == "setup":
        setup()
        return doctor()
    if argv[0] in ("stop", "clean"):
        if argv[0] == "clean":
            try:
                for d in devices():
                    adb("-s", d, "shell", f"rm -rf {THERE}")
            except build.Failed as e:
                print(e)
        if f"emulator-{PORT}" in devices():
            adb("-s", f"emulator-{PORT}", "emu", "kill")
        if argv[0] == "clean":
            time.sleep(5)
            if emulator_there():
                subprocess.run([tool("avdmanager"), "delete", "avd", "-n", NAME], stdout=subprocess.DEVNULL)
            for path in (FOLDER, os.path.join(build.OUT, "android"), os.path.join(build.LOST_AGE, "build", "tests", "android")):
                shutil.rmtree(path, ignore_errors=True)
        return 0
    if argv[0] != "play" or argv[1:2] == ["start"]:
        up()
    if argv[0] == "app":
        import android_app
        return android_app.main(argv[1:])
    os.environ["GSR_TEST_ON"] = build.ON = "android"        # also for the runs that prove.py starts
    if "GSR_TEST_LIMIT" not in os.environ:                  # everything takes several times longer in the emulator
        os.environ["GSR_TEST_LIMIT"], run.game.LIMIT = "1200", 1200
    return run.main(argv)
