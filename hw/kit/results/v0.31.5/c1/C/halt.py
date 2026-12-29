"""halt.py: stops my queue (run.py, the test it's in, its page and its wait for a slot: only what run.py itself started), stops my
servers and panel C through the program, gives my slots back, and puts down.flag when nothing of mine is left."""
import json, os, re, subprocess, sys, time
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8"); here = Path(__file__).parent; NW = 0x08000000
HELP = r"E:\craft-conductor\helpers"; SLOTS = Path(r"E:\craft-conductor\servers\_slots")
def procs():
    r = subprocess.run(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", "Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,CommandLine | ConvertTo-Json -Compress"], capture_output=True, creationflags=NW)
    return {p["ProcessId"]: (p["ParentProcessId"], p["Name"], p["CommandLine"] or "") for p in json.loads(r.stdout.decode("utf-8", "replace"))}
def under(all_, top):
    out, more = [], [top]
    while more:
        x = more.pop(); out.append(x); more += [p for p, v in all_.items() if v[0] == x and p not in out]
    return out
def slots(): return [m[1] for s in SLOTS.glob("slot*/who") if (m := re.match(r"(C-\S+) since", s.read_text(encoding="utf-8")))]
def free():
    for s in slots(): print("slot", s, subprocess.run([sys.executable, HELP + r"\mcslot.py", "free", s], capture_output=True, text=True, creationflags=NW).stdout.strip())
f = here / "run.pid"; all_ = procs()
if f.exists() and (top := int(f.read_text())) in all_ and "run.py" in all_[top][2]:
    for p in under(all_, top):
        if p in all_ and all_[p][1].lower() in ("python.exe", "node.exe", "powershell.exe"): print("ended", p, all_[p][2][-60:]); subprocess.run(["taskkill", "/F", "/PID", str(p)], capture_output=True, creationflags=NW)
f.unlink(missing_ok=True)
if "keep" not in sys.argv: print(subprocess.run([sys.executable, HELP + r"\kit0315.py", "down", "C"], capture_output=True, text=True, creationflags=NW).stdout.strip())
free(); time.sleep(8); free()
left = [(p, v[1], v[2][-70:]) for p, v in procs().items() if (v[1].startswith("java") and "h811" in v[2]) or (v[1].startswith("craft-conductor") and "30130" in v[2]) or ("mcslot.py" in v[2] and re.search(r"take C-", v[2]))]
print("left:", left, "| slots:", slots())
if not left and not slots() and "keep" not in sys.argv: (here / "down.flag").touch(); print("down.flag is there")
