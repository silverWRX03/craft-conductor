"""What lies in the test sign-in's Drive in my own servers' folders (read only: rclone lsjson). Only names that begin with test- are ever kept or printed; other folders are counted, not named."""
import json, re, subprocess, sys
from collections import Counter
from pathlib import Path
CC = Path(r"E:\craft-conductor\servers\v0.31.3-win11\h811\.craft-conductor"); exe = next((CC / "tools").rglob("rclone.exe")); conf = CC / "cloud" / "rclone.conf"
def ls(path, *more):
    r = subprocess.run([str(exe), "--config", str(conf), "--ask-password=false", "lsjson", "cc:" + path, *more], capture_output=True, text=True, encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW, timeout=600)
    if r.returncode: sys.exit("rclone: " + str(r.returncode))  # (its own words may hold an address)
    return json.loads(r.stdout)
dirs = [x for x in ls("Craft Conductor backups", "--dirs-only", "--no-modtime") if x["IsDir"]]; mine = [x["Name"] for x in dirs if re.fullmatch(r"test-1(328|331|402|403|404|427|455|461)[\w-]*", x["Name"])]
count = Counter(mine); print(len(dirs), "folders,", len(mine), "of them mine; twice the same name:", {k: n for k, n in count.items() if n > 1})
for name in sorted(count):
    if sys.argv[1:] and not any(name.startswith(a) for a in sys.argv[1:]): continue
    fs = ls(f"Craft Conductor backups/{name}", "--files-only", "--no-modtime"); print(name, "|", len(fs), "files |", sum(x["Size"] for x in fs) // 1024, "KB |", sorted(x["Name"] for x in fs))
