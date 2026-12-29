"""python conwin.py <out.json> <json>: lines typed in one real command window (cmd.exe; its window is never shown), and what the window shows after each.
json: {"program": "the program's file name", "env": {...}, "steps": [{"cd": folder or "", "line": what is typed, "secs": how long at most}]}
out: [{"line", "text", "secs", "seen": the program ran, "asked": it waited for a yes (answered with no), "left": it still runs}]   (after wt-check/hw/con0809.py)"""
import ctypes, json, os, subprocess, sys, time
from ctypes import wintypes as w
k = ctypes.WinDLL("kernel32", use_last_error=True); NW = 0x08000000  # (no window)
class C(ctypes.Structure): _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]
class S(ctypes.Structure): _fields_ = [("size", C), ("cur", C), ("attr", w.WORD), ("win", w.SMALL_RECT), ("most", C)]
class K(ctypes.Structure): _fields_ = [("d", w.BOOL), ("r", w.WORD), ("vk", w.WORD), ("sc", w.WORD), ("ch", ctypes.c_wchar), ("st", w.DWORD)]
class R(ctypes.Structure): _fields_ = [("t", w.WORD), ("k", K)]
class E(ctypes.Structure): _fields_ = [("n", w.DWORD), ("u", w.DWORD), ("pid", w.DWORD), ("h", ctypes.c_size_t), ("m", w.DWORD), ("t", w.DWORD), ("parent", w.DWORD), ("p", ctypes.c_long), ("f", w.DWORD), ("name", ctypes.c_wchar * 260)]
k.CreateFileW.restype = w.HANDLE; k.CreateToolhelp32Snapshot.restype = w.HANDLE
def running(name):
    s = k.CreateToolhelp32Snapshot(2, 0); e = E(); e.n = ctypes.sizeof(E); out = []; more = k.Process32FirstW(w.HANDLE(s), ctypes.byref(e))
    while more:
        if e.name.lower() == name.lower(): out.append(e.pid)
        more = k.Process32NextW(w.HANDLE(s), ctypes.byref(e))
    k.CloseHandle(w.HANDLE(s)); return out
class Window:
    def __init__(self, pid): self.pid = pid
    def __enter__(self):
        k.FreeConsole()
        if not k.AttachConsole(self.pid): raise OSError(f"no command window: {ctypes.get_last_error()}")
        self.i, self.o = (w.HANDLE(k.CreateFileW(x, 0xC0000000, 3, None, 3, 0, None)) for x in ("CONIN$", "CONOUT$")); return self
    def __exit__(self, *a): k.CloseHandle(self.i); k.CloseHandle(self.o); k.FreeConsole()
    def type(self, s):
        for ch in s:
            vk = 13 if ch == "\r" else 0; a = (R * 2)(R(1, K(1, 1, vk, 0, ch, 0)), R(1, K(0, 1, vk, 0, ch, 0))); n = w.DWORD(); k.WriteConsoleInputW(self.i, a, 2, ctypes.byref(n))
    def text(self):  # (a line that went on in the next row is one line again)
        i = S(); k.GetConsoleScreenBufferInfo(self.o, ctypes.byref(i)); wide = i.size.X; out = ""
        for y in range(i.cur.Y + 1):
            b = ctypes.create_unicode_buffer(wide + 1); n = w.DWORD(); k.ReadConsoleOutputCharacterW(self.o, b, wide, C(0, y), ctypes.byref(n)); row = b[:n.value]
            out += row if row and row[-1] not in " \0" else row.rstrip(" \0") + "\n"
        return "\n".join(x for x in out.split("\n") if x.strip())
def main(out, spec):
    name = spec["program"]; got = []; si = subprocess.STARTUPINFO(); si.dwFlags = 1; si.wShowWindow = 0
    for _ in range(40):  # (the panel closed just now: its last process may need a moment)
        if not running(name): break
        time.sleep(0.5)
    else: raise SystemExit(f"{name} runs already")
    c = subprocess.Popen(["cmd.exe", "/Q", "/K"], creationflags=NW, startupinfo=si, env={**os.environ, **spec.get("env", {})}); time.sleep(1.5)
    def read():
        with Window(c.pid) as win: return win.text()
    try:
        with Window(c.pid) as win: k.SetConsoleScreenBufferSize(win.o, C(200, 1000))  # (room for a long answer)
        for s in spec["steps"]:
            with Window(c.pid) as win: win.type((f'cd /d "{s["cd"]}"\r' if s.get("cd") else "") + "cls\r")
            time.sleep(1.5); t0 = time.time(); seen = asked = False; gone = 0
            with Window(c.pid) as win: win.type(s["line"] + "\r")
            while time.time() - t0 < s.get("secs", 300) and gone < 8:  # (over: it was there, and has been gone for two seconds)
                time.sleep(0.25); here = bool(running(name)); seen = seen or here; gone = 0 if here else gone + 1 if seen or time.time() - t0 > 20 else 0
                if here and not asked and "Type 'yes' to accept" in read():
                    asked = True
                    with Window(c.pid) as win: win.type("no\r")
            text = read(); got.append({"line": s["line"], "text": text, "secs": round(time.time() - t0 - 2, 1), "seen": seen, "asked": asked, "left": bool(running(name))})
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(c.pid)], capture_output=True, creationflags=NW)  # (the window of this script, and what was started in it)
        with open(out, "w", encoding="utf-8") as f: json.dump(got, f, ensure_ascii=False, indent=1)
if __name__ == "__main__": main(sys.argv[1], json.loads(sys.argv[2]))
