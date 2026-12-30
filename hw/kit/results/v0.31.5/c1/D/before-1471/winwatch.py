"""python winwatch.py <seconds> <out file>: every window that becomes visible on this PC meanwhile: time, pid, program, class, title length.
Two ways: a look every 25 ms (on a busy computer the pauses are longer: the longest one is written down), and Windows' own notice of each window that is
shown, which waits in line until it's read, so one that opened and closed between two looks is there too ("already gone").
Stops early when <out file>.stop is there."""
import ctypes, os, sys, threading, time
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
end, out = time.time() + float(sys.argv[1]), sys.argv[2]; before = set(look()); n = notices = 0; gap = 0.0; told = []; lock = threading.Lock()
HOOK = ctypes.WINFUNCTYPE(None, w.HANDLE, w.DWORD, w.HWND, w.LONG, w.LONG, w.DWORD, w.DWORD)
u.SetWinEventHook.restype = w.HANDLE; u.SetWinEventHook.argtypes = [w.DWORD, w.DWORD, w.HMODULE, HOOK, w.DWORD, w.DWORD, w.DWORD]
u.GetAncestor.restype = w.HWND; u.GetAncestor.argtypes = [w.HWND, w.UINT]
def shown(_h, _e, h, obj, child, _t, _ms):
    global notices
    if obj or child or not h: return
    here = u.IsWindow(w.HWND(h))
    if here and u.GetAncestor(h, 2) != h: return  # (a part of a window)
    notices += 1; p = w.DWORD(); u.GetWindowThreadProcessId(w.HWND(h), ctypes.byref(p))
    with lock: told.append((h, p.value, time.strftime('%H:%M:%S'), prog(p.value) if here else "?", cls(w.HWND(h)) if here else "", bool(here)))
shown = HOOK(shown); ready = threading.Event(); hooked = []
def listen():
    hooked.append(u.SetWinEventHook(0x8002, 0x8002, None, shown, 0, 0, 0)); ready.set(); m = w.MSG()  # EVENT_OBJECT_SHOW, every program
    while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0: u.DispatchMessageW(ctypes.byref(m))
threading.Thread(target=listen, daemon=True).start(); ready.wait(10)
with open(out, "w", encoding="utf-8") as f:
    def new(when, pid, name, c, rest): f.write(f"NEW {when} pid {pid} {name} class {c} {rest}\n"); f.flush()
    def heard():
        with lock: todo = told[:]; told.clear()
        for h, pid, when, name, c, here in todo:
            if h not in before: before.add(h); new(when, pid, name, c, "told by Windows" if here else "already gone")
    f.write(f"watching from {time.strftime('%H:%M:%S')}, {len(before)} windows open\n"); f.flush(); last = time.perf_counter()
    while time.time() < end and not os.path.exists(out + ".stop"):
        now = look(); n += 1; t = time.perf_counter(); gap = max(gap, t - last); last = t; heard()
        for h, pid in now.items():
            if h not in before: before.add(h); new(time.strftime('%H:%M:%S'), pid, prog(pid), cls(h), f"title of {u.GetWindowTextLengthW(h)} letters")
        time.sleep(0.025)
    time.sleep(0.5); heard()
    f.write(f"done {time.strftime('%H:%M:%S')}, looked {n} times, longest pause {gap * 1000:.0f} ms, {notices} notices from Windows{'' if hooked and hooked[0] else ' (NOT LISTENING)'}\n")
try: os.remove(out + ".stop")
except OSError: pass
