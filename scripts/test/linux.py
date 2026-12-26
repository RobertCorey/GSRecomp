"""The same tests in Linux, on any computer with Docker: nothing else to install.

  run.py linux engine | game | play ...     as without `linux`, in a container with this checkout's code and your ROMs
  run.py linux doctor                       what the container has
  run.py linux clean                        removes the container and its volume, with the build and the ROMs in it

The first time makes the image, which needs a network. Code goes in as it is now, uncommitted changes too; a later run builds
only what changed. ROMs are copied to a Docker volume on this computer and go nowhere else. Reports, and what failed tests
left, come back to build/tests/linux. `prove` and `diverge` compare two builds and are run without `linux`."""
import io
import os
import subprocess
import sys
import tarfile

import build

NAME = "gsrecomp-test"
# In the container: takes the files that differ, so that only they are compiled again, and drops those that are gone.
TAKE = r"""
import filecmp, os, shutil, subprocess, sys, tarfile
shutil.rmtree("/w/in", ignore_errors=True); os.makedirs("/w/in"); os.makedirs("/w/src", exist_ok=True)
tarfile.open(fileobj=sys.stdin.buffer, mode="r|").extractall("/w/in", filter="fully_trusted")
new = {os.path.relpath(os.path.join(d, f), "/w/in").replace(os.sep, "/") for d, _, fs in os.walk("/w/in") for f in fs}
git = ["git", "-C", "/w/src", "-c", "user.name=test", "-c", "user.email=test@localhost"]
if not os.path.exists("/w/src/.git"): subprocess.run([*git, "init", "-q"], check=True)
for f in subprocess.run([*git, "ls-files", "-z"], capture_output=True, text=True).stdout.split("\0"):
    if f and f not in new and os.path.lexists("/w/src/" + f): os.remove("/w/src/" + f)
n = 0
for f in new:
    a, b = "/w/in/" + f, "/w/src/" + f
    if not os.path.exists(b) or not filecmp.cmp(a, b, shallow=False):
        os.makedirs(os.path.dirname(b), exist_ok=True); shutil.copy(a, b); os.utime(b); n += 1
subprocess.run([*git, "add", "-A"], check=True); subprocess.run([*git, "commit", "-qm", "copy"], stdout=subprocess.DEVNULL)
print(f"  {n} files are new to the container", flush=True)
"""


def docker(*args, **more):
    try:
        return subprocess.run(["docker", *args], **more)
    except OSError:
        raise build.Unable("`docker` is not there: install Docker Desktop, or on a Mac `brew install colima docker` and `colima start`")


def quiet(*args):
    return docker(*args, capture_output=True, text=True)


def pack(files):
    """[(path here, name there)] as one tar, without this computer's names in it."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as t:
        for path, name in files:
            info = t.gettarinfo(path, name)
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            if info.isreg():
                with open(path, "rb") as f:
                    t.addfile(info, f)
            else:
                t.addfile(info)
    return out.getvalue()


def checkout():
    """[(path here, name there)] of this checkout's code as it is now."""
    listed = subprocess.run(["git", "-C", build.ROOT, "ls-files", "-co", "--exclude-standard", "-z"], capture_output=True, text=True)
    files = [(os.path.join(build.ROOT, n), n) for n in listed.stdout.split("\0") if n and os.path.exists(os.path.join(build.ROOT, n))]
    if not files:
        raise build.Unable("this is no Git checkout: " + listed.stderr.strip())
    return files


def unpack(back, name):
    """Reports, and what the failed tests left, into a folder of build/tests."""
    here = os.path.join(build.OUT, name)
    os.makedirs(here, exist_ok=True)
    try:
        with tarfile.open(fileobj=io.BytesIO(back)) as t:
            t.extractall(here, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
        print(f"  brought back to {here}")
    except tarfile.TarError:
        pass


def into(command, data):
    if docker("exec", "-i", NAME, *command, input=data).returncode:
        raise build.Unable("could not copy to the container")


def up():
    if quiet("info").returncode:
        raise build.Unable("Docker does not answer: start it first (Docker Desktop, or `colima start`)")
    state = quiet("inspect", "-f", "{{.State.Running}}", NAME)
    if state.returncode == 0:
        if "true" not in state.stdout and docker("start", NAME, stdout=subprocess.DEVNULL).returncode:
            raise build.Unable("the container does not start; `run.py linux clean` begins afresh")
        return
    print("  making the image, once", flush=True)
    with open(os.path.join(build.HERE, "Dockerfile"), "rb") as f:
        made = docker("build", "-t", NAME, "-", stdin=f, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        if made.returncode:
            raise build.Unable("the image could not be made:\n" + made.stdout[-1500:])
    if docker("run", "-d", "--name", NAME, "-v", NAME + ":/w", NAME, stdout=subprocess.DEVNULL).returncode:
        raise build.Unable("the container could not be made")


def main(argv):
    import run
    if not argv or argv[0] in ("-h", "--help") or argv[0] not in ("engine", "game", "play", "doctor", "clean"):
        print(__doc__)
        return 0 if argv and argv[0] in ("-h", "--help") else 3
    if argv[0] == "clean":
        quiet("rm", "-f", NAME)
        quiet("volume", "rm", NAME)
        quiet("rmi", NAME)
        return 0
    rest, named = run.without_roms(argv)
    up()
    into(["python3", "-c", TAKE], pack(checkout()))
    if argv[0] in ("game", "play"):
        roms = run.roms(named)
        if roms:
            into(["sh", "-c", "mkdir -p /w/roms && tar xf - -C /w/roms"], pack([(os.path.realpath(p), w + ".gba") for w, p in roms.items()]))
    jobs = ["-e", "GSR_TEST_JOBS=" + os.environ["GSR_TEST_JOBS"]] if "GSR_TEST_JOBS" in os.environ else []
    code = docker("exec", "-w", "/w/src", "-e", "GSR_TEST_ROM=/w/roms", *jobs, NAME, "python3", "scripts/test/run.py", *rest).returncode
    back = docker("exec", "-w", "/w/src/The Broken Seal/build/tests", NAME, "sh", "-c",
                  "tar cf - $(ls -d engine.json work/game.json work/out play/*.png 2>/dev/null)", stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    unpack(back, "linux")
    return code
