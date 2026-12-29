"""Wait for a quiet moment on this PC before something heavy (a server, the game, a browser test, several test files).
python quiet.py [MAX_CPU_PERCENT=70] [WAIT_SECONDS=300] [MIN_FREE_GB=4]
Exits 0 when the CPU stayed under the limit for 6 seconds and enough memory is free, 1 when it never did (it says so)."""
import ctypes
import sys
import time

cpu_max, wait, mem_min = [float(x) for x in (sys.argv[1:4] + ["70", "300", "4"][len(sys.argv) - 1:])][:3]
k = ctypes.windll.kernel32


class Mem(ctypes.Structure):
    _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(x, ctypes.c_ulonglong) for x in "abcdefg"]


def times():
    v = [ctypes.c_ulonglong() for _ in range(3)]
    k.GetSystemTimes(*map(ctypes.byref, v))
    return [x.value for x in v]  # idle, kernel (with idle), user


def sample(seconds=6):
    a = times()
    time.sleep(seconds)
    b = times()
    idle, total = b[0] - a[0], (b[1] - a[1]) + (b[2] - a[2])
    m = Mem()
    m.n = ctypes.sizeof(m)
    k.GlobalMemoryStatusEx(ctypes.byref(m))
    return 100 * (1 - idle / max(total, 1)), m.b / 2**30


end = time.monotonic() + wait
while True:
    cpu, free = sample()
    if cpu <= cpu_max and free >= mem_min:
        print(f"quiet: CPU {cpu:.0f}%, {free:.1f} GB free")
        sys.exit(0)
    if time.monotonic() >= end:
        print(f"still busy: CPU {cpu:.0f}%, {free:.1f} GB free")
        sys.exit(1)
    time.sleep(4)
