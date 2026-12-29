"""Runs a command as in a command window, without a window: python typed.py <out file> <json: [[prompt, what to type], ...]> <program> <arguments...>
Started with CREATE_NO_WINDOW it has a console of its own that nobody sees; the prompts are read from that console's screen and the answers typed into it."""
import ctypes, json, subprocess, sys, time
from ctypes import wintypes as W
k = ctypes.WinDLL("kernel32", use_last_error=True)
class Key(ctypes.Structure): _fields_ = [("down", W.BOOL), ("repeat", W.WORD), ("vk", W.WORD), ("scan", W.WORD), ("ch", W.WCHAR), ("ctrl", W.DWORD)]
class Rec(ctypes.Structure): _fields_ = [("type", W.WORD), ("key", Key)]
class SBI(ctypes.Structure): _fields_ = [("size", W._COORD), ("cur", W._COORD), ("attr", W.WORD), ("win", W.SMALL_RECT), ("max", W._COORD)]
k.CreateFileW.restype = W.HANDLE
k.WriteConsoleInputW.argtypes = [W.HANDLE, ctypes.POINTER(Rec), W.DWORD, ctypes.POINTER(W.DWORD)]
k.ReadConsoleOutputCharacterW.argtypes = [W.HANDLE, W.LPWSTR, W.DWORD, W._COORD, ctypes.POINTER(W.DWORD)]
k.GetConsoleScreenBufferInfo.argtypes = [W.HANDLE, ctypes.POINTER(SBI)]
cin, cout = (k.CreateFileW(n, 0xC0000000, 3, None, 3, 0, None) for n in ("CONIN$", "CONOUT$"))
def screen():
    i = SBI(); k.GetConsoleScreenBufferInfo(cout, ctypes.byref(i)); n = i.size.X * (i.cur.Y + 1); b = ctypes.create_unicode_buffer(n + 1); g = W.DWORD()
    k.ReadConsoleOutputCharacterW(cout, b, n, W._COORD(0, 0), ctypes.byref(g)); s = b[:g.value]
    return "\n".join(s[j:j + i.size.X].rstrip() for j in range(0, len(s), i.size.X)).strip()
def type_(text):
    for c in text + "\r":
        for down in (True, False): k.WriteConsoleInputW(cin, ctypes.byref(Rec(1, Key(down, 1, 13 if c == "\r" else 0, 0, c, 0))), 1, ctypes.byref(W.DWORD()))
if sys.argv[3] == "window":  # a command window as a person has it: cmd.exe, the lines typed one after the other: [[how long to wait before it, line], ...]
    p = subprocess.Popen(["cmd.exe", "/k", "prompt $G"], stdin=open('CONIN$'), stdout=open('CONOUT$', 'w'), stderr=subprocess.STDOUT); shots = []
    for wait, line in json.loads(sys.argv[2]):
        time.sleep(wait); shots.append(screen()); type_(line)
    time.sleep(3); shots.append(screen()); subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    open(sys.argv[1], "w", encoding="utf-8").write(json.dumps(shots)); sys.exit()
p = subprocess.Popen(sys.argv[3:], stdin=open('CONIN$'), stdout=open('CONOUT$', 'w'), stderr=subprocess.STDOUT); end = time.time() + 90; done = 0; answers = json.loads(sys.stdin.read()) if sys.argv[2] == "-" else json.loads(sys.argv[2])
while p.poll() is None and time.time() < end:
    s = screen()
    if done < len(answers) and s.endswith(answers[done][0].strip()): type_(answers[done][1]); done += 1
    time.sleep(0.15)
if p.poll() is None: p.kill()
time.sleep(0.2); open(sys.argv[1], "w", encoding="utf-8").write(json.dumps({"exit": p.returncode, "answered": done, "screen": screen()}))
