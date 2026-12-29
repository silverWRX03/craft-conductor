"""clean.py test-1219 +1319 ...: those servers of mine deleted through the app, for a clean start (+1319: every one whose name begins with "Test 1319")."""
from c import *
import shutil
for s in sys.argv[1:]:
    mine = [k for k, v in ids().items() if s[0] == "+" and (k == f"test-{s[1:]}" or k.startswith(f"test-{s[1:]}-") or re.match(rf"test {s[1:]}\b", v["name"].lower()))] if s[0] == "+" else [s]
    for x in mine:
        if x in ids():
            stop(x) if status(x)["state"] != "stopped" else None
            r = ui("return await u.deleteServer(a.sid, a.name)", sid=x, name=ids()[x]["name"]); say(x, r["gone"], r["said"][:200])
    for p in (HOME / f"elsewhere-{s[1:]}", D / f"{s[1:]}-copies", D / f"copies-{s[1:]}", D / f"elsewhere-{s[1:]}"):
        if s[0] == "+" and p.exists(): shutil.rmtree(p, ignore_errors=True); say(p, "gone" if not p.exists() else "STILL THERE")
