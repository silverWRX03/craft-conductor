"""python make.py <name> <nth> <loader> <minecraft> [mod,mod] : a server through the setup call, holding a slot while it's made."""
from c import *
name, nth, loader, mc = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4]
mods = [m for m in (sys.argv[5] if len(sys.argv) > 5 else "").split(",") if m]
with slot("make"): sid = new(name, loader, mc, nth, mods=mods)
local(sid); print("SID", sid, job(sid))
