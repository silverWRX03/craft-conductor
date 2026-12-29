"""python run.py 1219 1238 ... : one test after another, each with its log beside the results (practice\\ or here).
FRESH=1: first the test's own server of an earlier run is deleted through the app, so that it starts clean (a test that goes on with another's server keeps it)."""
import os, subprocess, sys, time
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8"); here = Path(__file__).parent; logs = here if os.environ.get("REAL") == "1" else here / "practice"
GOES_ON = {"1385", "1317", "1411"}
(here / "run.pid").write_text(str(os.getpid()))  # (halt.py stops what this started)
AFTER = {"1385": "1271", "1317": "1316", "1411": "1409"}  # goes on with that test's server
def clean(t):
    r = subprocess.run([sys.executable, str(here / "clean.py"), "+" + t], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=here, creationflags=0x08000000 | 0x4000)
    if (r.stdout + r.stderr).strip(): print(time.strftime("%H:%M:%S"), t, "cleaned:", (r.stdout + r.stderr)[-300:].strip(), flush=True)
for t in sys.argv[1:]:
    fresh = os.environ.get("FRESH") == "1"
    if fresh and t not in AFTER: clean(t)
    with open(logs / f"t{t}.log", "w", encoding="utf-8") as f:
        r = subprocess.run([sys.executable, str(here / f"t{t}.py")], stdout=f, stderr=f, cwd=here, creationflags=0x08000000 | 0x4000)
    text = (logs / f"t{t}.log").read_text(encoding="utf-8", errors="replace").splitlines()
    said = next((l for l in reversed(text) if "RESULT" in l), text[-1] if text else "")
    print(time.strftime("%H:%M:%S"), t, "exit", r.returncode, "|", said[:3000], flush=True)
    if fresh and r.returncode == 0 and f"RESULT {t} pass" in said and t not in AFTER.values():  # (a failed test's server stays, to look at)
        clean(t); t in AFTER and clean(AFTER[t])
