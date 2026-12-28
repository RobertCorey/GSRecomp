"""Runs one of the engine's tests on Android and ends as it did. CMake starts it with the program and its words (android.py, engine)."""
import os
import shlex
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.dont_write_bytecode = True
import android  # noqa: E402

THERE = f"{android.THERE}/engine"


def main(program, *words):
    if os.path.basename(program) == "gen_codegen_tests":    # part of the build, not a test: made for this computer (android.py)
        return subprocess.run([program, *words]).returncode
    there = f"{THERE}/{os.path.basename(program)}"
    android.adb("push", program, f"{there}/{os.path.basename(program)}")
    for i, word in enumerate(words):                        # the files it reads
        if os.path.isfile(word):
            words = *words[:i], f"{there}/{os.path.basename(word)}", *words[i + 1:]
            android.adb("push", word, words[i])
        elif word.startswith(os.path.dirname(program) + os.sep):    # a folder it makes for itself in the build
            words = *words[:i], f"{there}/made/{os.path.basename(word)}", *words[i + 1:]
    settings = [f"LD_LIBRARY_PATH={THERE}", f"TMPDIR={there}", f"HOME={there}", f"GBARECOMP_HEAL_TOOLCHAIN={android.THERE}/toolchain",
                f"GBARECOMP_HEAL_LLVM={android.THERE}/toolchain/llvm", f"GBARECOMP_HEAL_INCLUDE={THERE}/include"]
    command = " ".join(map(shlex.quote, [*settings, f"{there}/{os.path.basename(program)}", *words]))
    try:
        return subprocess.run([android.adb_program(), "shell", "-T", f"cd {there} && chmod 755 * && exec env {command}"],
                              stdin=subprocess.DEVNULL).returncode
    finally:
        android.adb("shell", f"rm -rf {there}")


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
