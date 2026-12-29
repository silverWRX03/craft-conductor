"""#574's fix (source from wt-574) with a real Minecraft server whose Java is frozen (NtSuspendProcess on our own child)."""
import ctypes, json, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, r"E:\craft-conductor\wt-574\src")
from cc import session, idle, start, stop, HOME
from craft_conductor.process import ServerProcess, ConsoleStuck
PS = "Get-CimInstance Win32_Process -Filter \"Name like 'java%'\" | Select ProcessId,CommandLine | ConvertTo-Json"
def javas():
    out = subprocess.run(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", PS], capture_output=True, text=True, creationflags=subprocess.CREATE_NO_WINDOW).stdout
    got = json.loads(out or "[]"); return {x["ProcessId"]: x["CommandLine"] for x in (got if isinstance(got, list) else [got])}
w = session(); sid = "gate-803"; idle(w, sid, 100); stop(w, sid); before = javas(); start(w, sid, 200)
sd = Path(HOME) / "servers" / sid / "server"
found = [{"CommandLine": c} for pid, c in javas().items() if pid not in before]
print("new java since the start:", len(found), found[0]["CommandLine"][:200] if found else None); stop(w, sid)
assert len(found) == 1
CommandLineToArgvW = ctypes.windll.shell32.CommandLineToArgvW; CommandLineToArgvW.restype = ctypes.POINTER(ctypes.c_wchar_p)
n = ctypes.c_int(); a = CommandLineToArgvW(found[0]["CommandLine"], ctypes.byref(n)); argv = [a[i] for i in range(n.value)]
p = ServerProcess(argv, sd, echo=False); p.start(); print("up:", p.wait_ready(120), "pid", p.proc.pid)
ctypes.windll.ntdll.NtSuspendProcess(ctypes.c_void_p(int(p.proc._handle))); print("frozen")
t = time.monotonic(); sent = 0
try:
    while time.monotonic() - t < 60: p.send("say " + "x" * 3000); sent += 1
except ConsoleStuck as e: print(f"after {sent} commands, {time.monotonic()-t:.1f} s: {e}")
t = time.monotonic(); p.stop(timeout=5); print(f"stop: {time.monotonic()-t:.1f} s, running: {p.running}, exit code {p.returncode}")
