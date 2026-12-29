"""The servers that several tests share, made when they aren't there. python prep.py [name...]"""
from elib import *
FUN = 'Fun; creative, and the 12" club'
SERVERS = {  # name: how it's made (kit.new)
    "Test 1413": dict(loader="fabric", minecraft="26.1.2", mods=["fabric-api", "appleskin", "balm", "waystones"], friends=True),
    "Test 1440": dict(loader="fabric", minecraft="26.1.2", mods=["fabric-api", "appleskin"], friends=True),
    FUN: dict(loader="fabric", minecraft="26.1.2", mods=["fabric-api"], friends=True),
    "Test 1412": dict(loader="fabric", minecraft="26.1.2", mods=["fabric-api"], friends=True),
    "Test 1284": dict(loader="fabric", minecraft="26.3", mods=["fabric-api"], friends=True),
    "Test 1284 NeoForge": dict(loader="neoforge", minecraft="26.3", mods=[], friends=True),
}
if __name__ == "__main__":
    w = kit.session(T)
    for name in sys.argv[1:] or SERVERS:
        sid = server(w, name, **SERVERS[name]); s = w.get("/api/status", sid=sid)
        if s["state"] != "stopped": m.stop(w, sid)
        no_trial_start(sid); say(name, sid, m.installed(w, sid))
