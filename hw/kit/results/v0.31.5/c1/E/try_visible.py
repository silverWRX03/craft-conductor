"""Dry run of visible_go.py's steps with tools/fakeprism.py in place of Prism: no window. Steps 1 and 4 start the real server (a slot);
nobody joins it, so they say that no player joined.   python try_visible.py 0 1 2 4 5 clean, or all (with an empty account in place of a sign-in)"""
import os, sys, json
from pathlib import Path
os.environ["VISIBLE_PRISM"] = json.dumps([sys.executable, str(Path(__file__).parent / "tools" / "fakeprism.py")]); os.environ.setdefault("LOOK", "8"); os.environ.setdefault("JOIN", "15")
import visible_go as v, sys, json
from elib import *
f = v.DIR / "accounts.json"
for n in sys.argv[1:]:
    say("--- step", n)
    if n == "all":
        if f.exists(): raise SystemExit("somebody is signed in there")
        f.write_text('{"accounts": [{}], "formatVersion": 3}'); v.everything(kit.up(T)); continue
    if n == "clean" and not f.exists(): f.write_text('{"accounts": [], "formatVersion": 3}')
    if v.ours() != ([], []): raise SystemExit("still open")
    {"0": v.step0, "1": v.step1, "2": v.step2, "4": v.step4, "5": v.step5, "clean": v.clean}[n](kit.session(T) if n in "14" else None)
