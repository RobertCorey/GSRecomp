"""Stands on this computer for one game that runs on Android, so that nothing else in these tests has to know: takes the same
words, settings and debug connection as the game, copies its folder there and back, and ends with it. android.py makes the
program that starts this."""
import hashlib
import io
import json
import os
import shlex
import socket
import subprocess
import sys
import tarfile
import threading
import time
import traceback

import android


def option(args, name):
    return args[args.index(name) + 1]


def reach(port, p):
    """A connection to the game once it answers: adb takes connections before there is anybody to talk to."""
    while p.poll() is None:
        s = socket.create_connection(("127.0.0.1", port))
        try:
            s.sendall(b'{"cmd":"ping"}\n')
            f = s.makefile("rb")
            if f.readline():
                return s, f
        except OSError:
            pass
        s.close()
        time.sleep(0.05)
    return None


def send(here, there):
    """A folder with its files, such as a save and the options; or one file, with those whose names go on from its own (files 4 to 9
    of a save)."""
    if os.path.isfile(here):
        here, name = os.path.split(here)
        names = [n for n in os.listdir(here) if n.startswith(name)]
    else:
        names = [n for n in (os.listdir(here) if os.path.isdir(here) else []) if n not in ("log.txt", "end")]
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as t:
        for name in names:
            t.add(os.path.join(here, name), name, filter=lambda i: i.replace(uid=2000, gid=2000, uname="", gname="", deep=False))
    android.adb("shell", f"mkdir -p {there}" + (f" && tar xf - -C {there}" if names else ""), input=out.getvalue() if names else b"")


def bring(there, here, pack="tar cf - --exclude '*.st' ."):
    """What the game wrote: the save, its options, a crash report. Savestates came at once."""
    back = android.adb("exec-out", f"cd {there} && {pack}")
    os.makedirs(here, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(back)) as t:
        t.extractall(here, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))


def run_folder(here, pid):
    """Where a game keeps this folder on the device while it runs; `pid` is that of the program here that stands for it."""
    return f"{android.THERE}/run/{os.path.basename(here)}-{pid}"


def main(*given):
    """Ends as the game did, or with 125 when it is this program that failed."""
    try:
        code = play(*given)
    except Exception:
        traceback.print_exc()
        code = 125
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


def play(serial, programs, library, rom, rom_there):
    os.environ["ANDROID_SERIAL"] = serial
    args = sys.argv[1:]
    here = os.path.dirname(option(args, "--save-path"))
    there = run_folder(here, os.getpid())
    port = int(option(args, "--tcp")) if "--tcp" in args else None
    # Taken before the game starts: once it says that the port is its own on the device, a tester comes to this one. Without it no
    # game starts, and the tester tries another port (game.py).
    try:
        door = socket.create_server(("127.0.0.1", port)) if port else None
    except OSError as e:
        print(f"android_game: port {port} on this computer: {e}", file=sys.stderr)
        return 1
    # Its cache of compiled code may be one that another run left, or that a test damaged.
    cache = os.environ.get("GBARECOMP_HEAL_CACHE", here)
    folders = [(here, there)] + ([] if cache.startswith(here) else [(cache, there + "/cache")])

    settings = {k: v for k, v in os.environ.items() if k.startswith(("GBARECOMP_", "GSR_", "SDL_")) and not k.startswith("GSR_TEST_")}
    # A setting may name a file of another run, such as the other game's save, and a word a savestate to start from.
    files = [(v, f"{there}-given/{os.path.basename(v)}") for v in (*settings.values(), *args)
             if os.path.isfile(v) and not v.startswith((rom, *(a for a, _ in folders)))]

    def away(text):
        for a, b in ((rom, rom_there), *files, *folders):
            text = text.replace(a, b)
        return text

    for a, b in folders:
        send(a, b)
    for a, b in files:
        send(a, os.path.dirname(b))
    healing = [f"GBARECOMP_HEAL_TOOLCHAIN={android.THERE}/toolchain", f"GBARECOMP_HEAL_LLVM={android.THERE}/toolchain/llvm",
               f"GBARECOMP_HEAL_INCLUDE={programs}/include"]
    words = [f"LD_LIBRARY_PATH={programs}", f"HOME={there}", f"TMPDIR={there}", *healing, *(f"{k}={away(v)}" for k, v in settings.items()),
             f"{programs}/gsr_run", f"{programs}/{library}", *map(away, args)]
    # No file may grow beyond this (alone.py): a write that would fails, and does not end the game.
    limit = f"trap '' XFSZ && ulimit -f {int(os.environ['GSR_TEST_FILE_LIMIT']) // 512} && " if "GSR_TEST_FILE_LIMIT" in os.environ else ""
    # Its standard input stays open as long as this program lives, however it ends; the game ends with it.
    p = subprocess.Popen([android.adb_program(), "shell", "-T", f"cd {there} && {limit}exec env " + " ".join(map(shlex.quote, words))],
                         stdin=subprocess.PIPE)
    forwarded = None
    try:
        if port:
            forwarded = int(android.adb("forward", "tcp:0", f"tcp:{port}"))
            threading.Thread(target=serve, args=(door, forwarded, p, here, there, os.path.basename(option(args, "--save-path"))), daemon=True).start()
        code = p.wait()
        for a, b in folders[::-1]:
            bring(b, a)
    finally:
        if forwarded:
            android.adb("forward", "--remove", f"tcp:{forwarded}")
        android.adb("shell", f"rm -rf {there} {there}-given")
    return code


def serve(door, forwarded, p, here, there, save):
    """Hands on commands and answers until the game ends. One tester at a time; another may come after it (run.py play)."""
    link = reach(forwarded, p)
    if not link:
        return
    game, answers = link
    while True:
        tester, _ = door.accept()
        tester.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        with tester, tester.makefile("rb") as asks:
            for line in asks:
                path = None
                if b'"path"' in line:
                    ask = json.loads(line)
                    path = ask["path"]
                    ask["path"] = f"{there}/{hashlib.sha1(path.encode()).hexdigest()[:16]}.st"
                    if ask["cmd"] == "savestate_load" and os.path.exists(path):
                        android.adb("push", path, ask["path"])
                    line = (json.dumps(ask) + "\n").encode()
                try:
                    game.sendall(line)
                    answer = answers.readline()
                except OSError:
                    answer = b""
                if not answer:
                    return
                if path and ask["cmd"] != "savestate_load" and json.loads(answer).get("ok"):
                    android.adb("pull", ask["path"], path)
                # Loading writes what the game has still to save, and a test may look at the save then.
                if path and ask["cmd"] == "savestate_load" and json.loads(answer).get("ok"):
                    names = [n for n in android.shell(f"ls {there}").splitlines() if n.startswith(save)]
                    if names:
                        bring(there, here, "tar cf - " + shlex.join(names))
                tester.sendall(answer)

