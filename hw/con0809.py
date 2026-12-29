"""python con0809.py <exe>: commands typed in a command window (#809): what the window shows, and `web-password --set` asking in its own."""
import ctypes, json, os, subprocess, sys, tempfile, time
from ctypes import wintypes as w
k = ctypes.WinDLL("kernel32", use_last_error=True)
class C(ctypes.Structure): _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]
class K(ctypes.Structure): _fields_ = [("d", w.BOOL), ("r", w.WORD), ("vk", w.WORD), ("sc", w.WORD), ("ch", ctypes.c_wchar), ("st", w.DWORD)]
class R(ctypes.Structure): _fields_ = [("t", w.WORD), ("k", K)]
class E(ctypes.Structure): _fields_ = [("n", w.DWORD), ("u", w.DWORD), ("pid", w.DWORD), ("h", ctypes.c_size_t), ("m", w.DWORD), ("t", w.DWORD), ("parent", w.DWORD), ("p", ctypes.c_long), ("f", w.DWORD), ("name", ctypes.c_wchar * 260)]
k.CreateFileW.restype = w.HANDLE; k.CreateToolhelp32Snapshot.restype = w.HANDLE
def programs():
    s = k.CreateToolhelp32Snapshot(2, 0); e = E(); e.n = ctypes.sizeof(E); out = []; more = k.Process32FirstW(w.HANDLE(s), ctypes.byref(e))
    while more: out.append((e.name.lower(), e.pid, e.parent)); more = k.Process32NextW(w.HANDLE(s), ctypes.byref(e))
    k.CloseHandle(w.HANDLE(s)); return out
class Window:
    def __init__(self, pid): self.pid = pid
    def __enter__(self):
        k.FreeConsole(); assert k.AttachConsole(self.pid), ctypes.get_last_error()
        self.i, self.o = (w.HANDLE(k.CreateFileW(x, 0xC0000000, 3, None, 3, 0, None)) for x in ("CONIN$", "CONOUT$")); return self
    def __exit__(self, *a): k.CloseHandle(self.i); k.CloseHandle(self.o); k.FreeConsole()
    def type(self, s):
        for ch in s:
            vk = 13 if ch == "\r" else 0; a = (R * 2)(R(1, K(1, 1, vk, 0, ch, 0)), R(1, K(0, 1, vk, 0, ch, 0))); n = w.DWORD(); k.WriteConsoleInputW(self.i, a, 2, ctypes.byref(n))
    def text(self):
        out = []
        for y in range(80):
            b = ctypes.create_unicode_buffer(200); n = w.DWORD(); k.ReadConsoleOutputCharacterW(self.o, b, 110, C(0, y), ctypes.byref(n)); out.append(b.value[:110].rstrip())
        return "\n".join(x for x in out if x)
def cmd():
    si = subprocess.STARTUPINFO(); si.dwFlags = 1; si.wShowWindow = 0
    p = subprocess.Popen(["cmd.exe", "/Q", "/K"], creationflags=0x08000000, startupinfo=si); time.sleep(1); return p
exe = os.path.abspath(sys.argv[1]); home = tempfile.mkdtemp(); os.environ["CRAFT_CONDUCTOR_HOME"] = home
os.chdir(os.path.dirname(exe)); name = os.path.basename(exe); log = open("con0809.txt", "w", encoding="utf-8"); bad = []
def check(ok, what): log.write(("ok   " if ok else "FAIL ") + what + "\n"); bad.extend([] if ok else [what])
c = cmd()
for args, want in (("--version", "Craft Conductor 0.31"), ("web-password", "web UI sign-in"), ("web-password --reset", "is back to PASSWORD"), ("uninstall", "--yes"), ("firewall list", "irewall")):
    with Window(c.pid) as win: win.type(f"cls\r{name} {args}\r"); time.sleep(12); t = win.text()
    log.write(f"== {args}\n{t}\n"); check(want in t and "stopped unexpectedly" not in t, args)
with Window(c.pid) as win: win.type(f"cls\r{name} web-password --set\r")
time.sleep(12); mine = [x for x in programs() if x[0] == name.lower()]; starters = {x[1] for x in mine}
app = next((x[1] for x in mine if x[2] in starters), None); check(app is not None, "--set is waiting for an answer")
if app:
    with Window(app) as win: t1 = win.text(); win.type("test-Word-0809\r"); time.sleep(1); win.type("test-Word-0809\r"); time.sleep(3); t2 = win.text(); win.type("\r")
    log.write(f"== --set, its own window\n{t1}\n-- after\n{t2}\n"); check("New password" in t1, "asks"); check("password changed" in t2 and "test-Word" not in t2, "changed, and not shown"); check("Press Enter" in t2, "stays readable")
    time.sleep(6); check(not [x for x in programs() if x[0] == name.lower()], "Enter closes it")
with Window(c.pid) as win: win.type("cls\recho still-here\r"); time.sleep(2); t = win.text()
check("still-here" in t, "the command window still works"); files = [os.path.join(d, f) for d, _, fs in os.walk(home) for f in fs]
for f in files: check(b"test-Word" not in open(f, "rb").read(), "not in " + os.path.basename(f))
check(any(f.endswith("web-auth.json") for f in files), "a password was saved"); subprocess.run(["taskkill", "/F", "/T", "/PID", str(c.pid)], capture_output=True, creationflags=0x08000000)
log.write("RESULT " + ("pass" if not bad else "fail: " + "; ".join(bad)) + "\n"); log.close()
