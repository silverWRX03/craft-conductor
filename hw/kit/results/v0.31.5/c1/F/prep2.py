"""The servers of 1234, 1235, 1345 and 1233, made when they aren't there (each one's setup starts Minecraft once, in a slot)."""
from flib import *
w = kit.session(T); OLD_ENOUGH = ["appleskin", "balm", "waystones", "jade", "ferrite-core", "lithium", "clumps", "krypton"]
for name, how in {"Secret other 1345": dict(minecraft="26.1.2"), "Test 1234": dict(loader="fabric", minecraft="26.1.2", mods=["fabric-api", *OLD_ENOUGH], friends=True), "Test 1235 day": dict(minecraft="26.1.2"),
                  "Test 1235 other": dict(minecraft="26.1.2"), "Test 1233": dict(loader="fabric", minecraft="26.1.2", mods=["fabric-api"], friends=True), "Test 1233 friend's": dict(minecraft="26.1.2", friends=True)}.items():
    try: sid = server(w, name, **how); s = w.get("/api/status", sid=sid); say(name, sid, s["state"], (s.get("last_job") or {}).get("message"))
    except Exception as e: say(name, "FAILED", repr(e)[:400])
