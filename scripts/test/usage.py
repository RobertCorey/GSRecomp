"""What a running program uses, on Linux and on the Mac: private memory in KiB, processor seconds, threads, open files."""
import ctypes
import os
import sys


class _Rusage(ctypes.Structure):                            # struct rusage_info_v2, up to what is needed; the rest is room
    _fields_ = [("uuid", ctypes.c_uint8 * 16)] + [(k, ctypes.c_uint64) for k in (
        "user", "system", "idle", "wakeups", "pageins", "wired", "resident", "footprint")] + [("rest", ctypes.c_uint64 * 40)]


class _Task(ctypes.Structure):                              # struct proc_taskinfo
    _fields_ = [(k, ctypes.c_uint64) for k in ("virtual", "resident", "user", "system", "tuser", "tsystem")] + [("n", ctypes.c_int32 * 12)]


def _mac(pid):
    lib = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
    base = (ctypes.c_uint32 * 2)()
    ctypes.CDLL(None).mach_timebase_info(base)
    r, t = _Rusage(), _Task()
    if lib.proc_pid_rusage(pid, 2, ctypes.byref(r)) or lib.proc_pidinfo(pid, 4, ctypes.c_uint64(0), ctypes.byref(t), ctypes.sizeof(t)) <= 0:
        raise OSError(f"no program {pid}")
    room = ctypes.create_string_buffer(8 * 4096)
    files = lib.proc_pidinfo(pid, 1, ctypes.c_uint64(0), room, len(room)) // 8
    return dict(RssAnon=r.footprint // 1024, RssFile=0, VmData=r.resident // 1024, Threads=t.n[9], files=files, maps=0,
                cpu=round((r.user + r.system) * base[0] / base[1] / 1e9, 2))


def of(pid):
    if sys.platform == "darwin":
        return _mac(pid)
    at, out = f"/proc/{pid}/", {}
    with open(at + "status") as f:
        for line in f:
            k, _, v = line.partition(":")
            if k in ("RssAnon", "RssFile", "Threads", "VmData"):
                out[k] = int(v.split()[0])
    with open(at + "stat") as f:
        s = f.read().rpartition(")")[2].split()
    out["cpu"] = round((int(s[11]) + int(s[12])) / os.sysconf("SC_CLK_TCK"), 2)
    out["files"] = len(os.listdir(at + "fd"))
    with open(at + "maps") as f:
        out["maps"] = sum(1 for _ in f)
    return out
