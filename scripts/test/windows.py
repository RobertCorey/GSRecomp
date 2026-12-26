"""The same tests in Windows 11, in a virtual machine on a Mac with an Apple processor. On a Windows computer leave out `windows`.

  run.py windows engine | game | play ...     as without `windows`, in the virtual machine with this checkout's code and your ROMs
  run.py windows doctor                       what the machine has
  run.py windows setup --iso FILE --accept-licence        makes the machine: about half an hour, and nobody has to answer anything
  run.py windows start | stop                 turns it on or off; the others turn it on when they need it
  run.py windows clean                        deletes it, with the build and the ROMs in it

FILE is Microsoft's free trial for Arm processors, "Windows 11 IoT Enterprise LTSC Evaluation, ARM64 edition", from
https://www.microsoft.com/evalcenter/download-windows-11-iot-enterprise-ltsc-eval; --accept-licence says that you have read its
terms and agree. It runs for 90 days; after that `clean` and `setup` make a new one. `brew install qemu` gives the machine to run it on.

The compiler, SDL and the games are the ordinary 64-bit Intel ones a player uses; Windows translates them for the processor. Pictures
are drawn by Mesa, in software, as in `run.py linux`: this shows faults with Windows, not with a graphics driver.
It listens on this computer only, by a key made for it. ROMs are copied to its disk and go nowhere else."""
import argparse
import hashlib
import io
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tarfile
import time
import urllib.request

import build
import linux

FOLDER = os.environ.get("GSR_TEST_WINDOWS") or os.path.expanduser("~/.cache/gsrecomp-test-windows")
PORT = 5522
DISK, KEY, MONITOR = (os.path.join(FOLDER, n) for n in ("windows.qcow2", "key", "monitor"))
# Each with its SHA-256: ssh and the compiler's base for the machine, a Python for the tests, the driver for its network
# card, and OpenGL drawn by the processor.
FILES = {
    "OpenSSH-ARM64.zip": ("https://github.com/PowerShell/Win32-OpenSSH/releases/download/10.4.0.0p1-Preview/OpenSSH-ARM64.zip",
                          "d2b1928225479fec9e0c938f527fdb5ed676446cca1bbcc5af84aca1f272842e"),
    "msys2.tar.zst": ("https://github.com/msys2/msys2-installer/releases/download/2026-12-16/msys2-base-x86_64-20261216.tar.zst",
                      "141780c768fa7eaa8c31a50edd48cbcf3190380248423379694d7c0a445dba43"),
    "python.zip": ("https://api.nuget.org/v3-flatcontainer/python/3.13.9/python.3.13.9.nupkg", "ea7541c98f77b6f344460b88db6e677573069979bcbf0ba18747cc2c125aba25"),
    "virtio.iso": ("https://fedorapeople.org/groups/virt/virtio-win/direct-downloads/archive-virtio/virtio-win-0.1.302-1/virtio-win-0.1.302.iso",
                   "303f7ae40dad495d6ae474fdc571df58958a4dbc5c37a522d80f9a203867949d"),
    "mesa.7z": ("https://github.com/pal1000/mesa-dist-win/releases/download/26.3.3/mesa3d-26.3.3-release-msvc.7z",
                "13e1eac06eae95235d9fc539479e76249aae620073db2a9f3724c25a4d92f48c"),
}
PACKAGES = "git " + " ".join("mingw-w64-x86_64-" + n for n in ("gcc", "cmake", "ninja", "SDL2", "zlib"))
# In the machine: starts Python with the compiler in reach. OpenGL is Mesa's, copied beside the games (build.py).
RUN = r"""@echo off
set PATH=C:\gsr\python\tools;C:\msys64\mingw64\bin;C:\msys64\usr\bin;%PATH%
set MSYSTEM=MINGW64
set PYTHONUTF8=1
set GSR_TEST_ROM=C:\gsr\roms
set GSR_TEST_TOOLCHAIN=C:/msys64/mingw64
set GSR_TEST_OPENGL=C:\gsr\mesa\x64
set GALLIUM_DRIVER=llvmpipe
set GSR_TEST_LIMIT=1200
if exist C:\gsr\src cd /d C:\gsr\src
python %*
"""


def ssh(command, **more):
    return subprocess.run(["ssh", *access("-p"), "tester@127.0.0.1", command], **more)


def access(port):
    return ["-i", KEY, port, str(PORT), "-o", "IdentitiesOnly=yes", "-o", f"UserKnownHostsFile={FOLDER}/known_hosts",
            "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=5", "-o", "LogLevel=ERROR", "-F", "none"]


def there(command, what, **more):
    r = ssh(command, **more)
    if r.returncode:
        text = ((r.stdout or b"") + (r.stderr or b"")).decode(errors="replace") if isinstance(r.stdout or r.stderr, bytes) else ""
        raise build.Unable(f"{what} did not work in the virtual machine\n{text[-1500:]}")
    return r


def copy(path, name):
    if subprocess.run(["scp", "-q", *access("-P"), path, f"tester@127.0.0.1:{name}"]).returncode:
        raise build.Unable(f"could not copy {os.path.basename(path)} to the virtual machine")


def write(text, name):
    path = os.path.join(FOLDER, os.path.basename(name))
    with open(path, "w", newline="\r\n" if name.endswith(".cmd") else "\n") as f:
        f.write(text)
    copy(path, name)


def answers():
    return ssh("ver", capture_output=True).returncode == 0


def tell(word):
    """A command for the machine's monitor. False when it is off."""
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(5)
            s.connect(MONITOR)
            s.sendall(word.encode() + b"\n")
            time.sleep(0.3)
            s.recv(65536)
        return True
    except OSError:
        return False


def turn_on(*more):
    qemu = shutil.which("qemu-system-aarch64")
    if not qemu:
        raise build.Unable("the virtual machine needs QEMU: brew install qemu")
    firmware = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(qemu))), "share", "qemu", "edk2-aarch64-code.fd")
    cores = max(2, min(8, (os.cpu_count() or 4) // 2))
    with open(os.path.join(FOLDER, "machine.log"), "w") as log:
        subprocess.Popen([qemu, "-name", "gsrecomp-test-windows", "-machine", "virt", "-accel", "hvf", "-cpu", "host", "-smp", str(cores),
                          "-m", "10G", "-display", "none", "-device", "ramfb", "-device", "qemu-xhci", "-device", "usb-kbd", "-device", "usb-tablet",
                          "-drive", f"if=pflash,format=raw,readonly=on,file={firmware}", "-drive", f"if=pflash,format=raw,file={FOLDER}/firmware.fd",
                          "-drive", f"if=none,id=disk,file={DISK},format=qcow2,discard=unmap,cache=writeback",
                          "-device", "nvme,drive=disk,serial=gsrecomp,bootindex=0",
                          "-netdev", f"user,id=net,hostfwd=tcp:127.0.0.1:{PORT}-:22", "-device", "virtio-net-pci,netdev=net",
                          "-monitor", f"unix:{MONITOR},server,nowait", *more],
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)


def wait(minutes, each=lambda: None):
    end = time.time() + minutes * 60
    while time.time() < end:
        if answers():
            return
        if not tell("info status"):
            with open(os.path.join(FOLDER, "machine.log")) as f:
                raise build.Unable("the virtual machine ended: " + f.read()[-600:])
        each()
        time.sleep(3)
    tell(f"screendump {FOLDER}/screen.ppm")
    raise build.Unable(f"Windows did not answer in {minutes} minutes. Its screen: {FOLDER}/screen.ppm")


def up():
    if not os.path.exists(DISK):
        raise build.Unable("there is no virtual machine yet: run.py windows setup")
    if not tell("info status"):
        print("  starting Windows", flush=True)
        turn_on()
        time.sleep(3)
    wait(6)


def fetch(name):
    url, sha = FILES[name]
    path = os.path.join(FOLDER, name)
    if not os.path.exists(path):
        print(f"  fetching {name}", flush=True)
        with urllib.request.urlopen(url) as r, open(path + ".part", "wb") as f:
            shutil.copyfileobj(r, f)
        os.replace(path + ".part", path)
    with open(path, "rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != sha:
            raise build.Unable(f"{path} is not the file that was expected")
    return path


def setup(argv):
    ap = argparse.ArgumentParser(prog="run.py windows setup")
    ap.add_argument("--iso", required=True, help="Microsoft's trial, see run.py windows")
    ap.add_argument("--accept-licence", action="store_true", help="you agree to Microsoft's terms for it")
    a = ap.parse_args(argv)
    if not a.accept_licence:
        raise build.Unable("Windows cannot be installed without agreeing to its licence: add --accept-licence if you do")
    if not build.MAC or os.uname().machine != "arm64":
        raise build.Unable("this makes the machine on a Mac with an Apple processor only")
    iso = os.path.abspath(os.path.expanduser(a.iso))
    if not os.path.isfile(iso):
        raise build.Unable(f"there is no {iso}")
    os.makedirs(FOLDER, exist_ok=True)
    if shutil.disk_usage(FOLDER).free < 40 * 2 ** 30:
        raise build.Unable("it needs 40 GB of free disk")
    if not os.path.exists(os.path.join(FOLDER, "installed")):
        install(iso)
    outfit()


def install(iso):
    if os.path.exists(DISK):
        raise build.Unable("an earlier setup did not finish: run.py windows clean, then again")
    for name in FILES:
        fetch(name)
    if not os.path.exists(KEY):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "gsrecomp-test", "-f", KEY], check=True)
    # A small disk with the answers to Windows' questions, the network driver and ssh.
    own, answers_iso = os.path.join(FOLDER, "answers"), os.path.join(FOLDER, "answers.iso")
    shutil.rmtree(own, ignore_errors=True)
    shutil.copytree(os.path.join(build.HERE, "windows_vm"), own)
    with open(own + "/autounattend.xml", encoding="utf-8") as f:
        text = f.read()
    with open(own + "/autounattend.xml", "w", encoding="utf-8") as f:       # nobody needs it: ssh takes the key only
        f.write(text.replace("@PASSWORD@", secrets.token_urlsafe(18) + "a1A!"))
    shutil.copy(KEY + ".pub", own + "/authorized_keys")
    shutil.unpack_archive(os.path.join(FOLDER, "OpenSSH-ARM64.zip"), own)
    place = subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", os.path.join(FOLDER, "virtio.iso")], capture_output=True, text=True, check=True)
    volume = re.search(r"/Volumes/.*", place.stdout).group().strip()
    try:
        shutil.copytree(volume + "/NetKVM/w11/ARM64", own + "/NetKVM")
        os.chmod(own + "/NetKVM", 0o755)                    # as on the read-only disk it could not be deleted
    finally:
        subprocess.run(["hdiutil", "detach", "-quiet", volume])
    if os.path.exists(answers_iso):
        os.remove(answers_iso)
    subprocess.run(["hdiutil", "makehybrid", "-quiet", "-iso", "-joliet", "-default-volume-name", "ANSWERS", "-o", answers_iso, own], check=True)
    qemu = os.path.dirname(os.path.dirname(os.path.realpath(shutil.which("qemu-system-aarch64") or "/")))
    shutil.copy(qemu + "/share/qemu/edk2-aarch64-vars.fd", FOLDER + "/firmware.fd")
    os.chmod(FOLDER + "/firmware.fd", 0o644)
    if os.path.exists(FOLDER + "/known_hosts"):
        os.remove(FOLDER + "/known_hosts")
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", DISK, "80G"], check=True)
    print("  installing Windows", flush=True)
    turn_on("-drive", f"if=none,id=cd,file={iso},format=raw,media=cdrom,readonly=on", "-device", "usb-storage,drive=cd,bootindex=1",
            "-drive", f"if=none,id=own,file={answers_iso},format=raw,media=cdrom,readonly=on", "-device", "usb-storage,drive=own")
    for _ in range(40):                                     # "Press any key to boot from CD"
        time.sleep(1)
        tell("sendkey ret")
    wait(60)
    time.sleep(20)
    stop()
    open(os.path.join(FOLDER, "installed"), "w").close()
    for path in (answers_iso, own + "/autounattend.xml"):
        os.remove(path)
    shutil.rmtree(own)


def outfit():
    """The compiler and Python, in the machine."""
    up()
    # A trial that is not activated turns itself off after an hour.
    there("cscript //nologo C:\\Windows\\System32\\slmgr.vbs /ato", "activating the trial", stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print("  installing the compiler", flush=True)
    there("if not exist C:\\gsr\\roms mkdir C:\\gsr\\roms", "making a folder")
    write(RUN, "C:/gsr/run.cmd")
    copy(fetch("msys2.tar.zst"), "C:/gsr/msys2.tar.zst")
    copy(fetch("python.zip"), "C:/gsr/python.zip")
    copy(fetch("mesa.7z"), "C:/gsr/mesa.7z")
    quiet = dict(stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    there("cd /d C:\\ && if not exist C:\\msys64\\usr\\bin\\bash.exe C:\\Windows\\System32\\tar.exe xf C:\\gsr\\msys2.tar.zst", "unpacking MSYS2", **quiet)
    there("if not exist C:\\gsr\\python mkdir C:\\gsr\\python", "making a folder")
    there("C:\\Windows\\System32\\tar.exe xf C:\\gsr\\python.zip -C C:\\gsr\\python", "unpacking Python", **quiet)
    there("if not exist C:\\gsr\\mesa mkdir C:\\gsr\\mesa", "making a folder")
    there("C:\\Windows\\System32\\tar.exe xf C:\\gsr\\mesa.7z -C C:\\gsr\\mesa x64", "unpacking Mesa", **quiet)
    bash = "set MSYSTEM=MINGW64&& C:\\msys64\\usr\\bin\\bash.exe -lc "
    there(bash + '"pacman-key --init && pacman-key --populate msys2"', "the first start of MSYS2", **quiet)
    for _ in range(2):                                      # the first may only renew pacman itself, and ends its own shell
        ssh(bash + '"pacman --noconfirm -Syu"', **quiet)
    there(bash + f'"pacman --noconfirm --needed -S {PACKAGES}"', "installing the compiler", **quiet)
    there("del C:\\gsr\\msys2.tar.zst C:\\gsr\\python.zip C:\\gsr\\mesa.7z", "tidying up")


def stop():
    if tell("info status"):
        ssh("shutdown /s /t 0", capture_output=True)
        for _ in range(90):
            time.sleep(1)
            if not tell("info status"):
                return
        tell("quit")


def main(argv):
    import run
    if not argv or argv[0] not in ("engine", "game", "play", "doctor", "setup", "start", "stop", "clean"):
        print(__doc__)
        return 0 if argv and argv[0] in ("-h", "--help") else 3
    if argv[0] == "setup":
        setup(argv[1:])
        argv = ["doctor"]
    if argv[0] in ("stop", "clean"):
        stop()
        if argv[0] == "clean":
            shutil.rmtree(FOLDER, ignore_errors=True)
        return 0
    up()
    if argv[0] == "start":
        return 0
    write(RUN, "C:/gsr/run.cmd")
    rest, named = run.without_roms(argv)
    write(linux.TAKE.replace("/w/", "C:/gsr/"), "C:/gsr/take.py")
    there("C:\\gsr\\run.cmd C:\\gsr\\take.py", "copying the code", input=linux.pack(linux.checkout()))
    if argv[0] in ("game", "play"):
        for which, path in run.roms(named).items():
            copy(os.path.realpath(path), f"C:/gsr/roms/{which}.gba")
    jobs = f"set GSR_TEST_JOBS={os.environ['GSR_TEST_JOBS']}&& " if "GSR_TEST_JOBS" in os.environ else ""
    code = ssh(jobs + "C:\\gsr\\run.cmd scripts\\test\\run.py " + subprocess.list2cmdline(rest)).returncode
    back = ssh('cd /d "C:\\gsr\\src\\The Broken Seal\\build\\tests" && C:\\Windows\\System32\\tar.exe cf - '
               '--exclude work/run engine.json work play', stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    linux.unpack(back, "windows")
    return code
