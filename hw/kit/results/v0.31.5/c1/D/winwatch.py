"""python winwatch.py <seconds> <out file>: every window that becomes visible on this PC meanwhile (looked at every 25 ms): time, pid, program, class, title length.
Stops early when <out file>.stop is there."""
import ctypes, os, sys, time
from ctypes import wintypes as w
u, k = ctypes.windll.user32, ctypes.windll.kernel32
k.OpenProcess.restype = w.HANDLE
P = ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)
def look():
    got = {}
    def one(h, _):
        if u.IsWindowVisible(h):
            p = w.DWORD(); u.GetWindowThreadProcessId(h, ctypes.byref(p)); got[h] = p.value
        return True
    u.EnumWindows(P(one), 0); return got
def prog(pid):
    h = k.OpenProcess(0x1000, False, pid)
    if not h: return "?"
    b = ctypes.create_unicode_buffer(600); n = w.DWORD(600); k.QueryFullProcessImageNameW(w.HANDLE(h), 0, b, ctypes.byref(n)); k.CloseHandle(w.HANDLE(h)); return os.path.basename(b.value)
def cls(h): b = ctypes.create_unicode_buffer(200); u.GetClassNameW(h, b, 200); return b.value
end, out = time.time() + float(sys.argv[1]), sys.argv[2]; before = set(look()); n = 0
with open(out, "w", encoding="utf-8") as f:
    f.write(f"watching from {time.strftime('%H:%M:%S')}, {len(before)} windows open\n"); f.flush()
    while time.time() < end and not os.path.exists(out + ".stop"):
        now = look(); n += 1
        for h, pid in now.items():
            if h not in before:
                before.add(h); f.write(f"NEW {time.strftime('%H:%M:%S')} pid {pid} {prog(pid)} class {cls(h)} title of {u.GetWindowTextLengthW(h)} letters\n"); f.flush()
        time.sleep(0.025)
    f.write(f"done {time.strftime('%H:%M:%S')}, looked {n} times\n")
try: os.remove(out + ".stop")
except OSError: pass
