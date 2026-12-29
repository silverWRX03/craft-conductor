"""1385: craft-conductor.toml open in another program: the roll back is refused whole; closed, it goes through. (After t1271, on its server.)"""
from c import *
sid = "test-1271"; c = Check(1385)
name = next(b["name"] for b in backups(sid) if "before" in b["name"])
def now(): return listed(sid), mc(sid), mods_files(sid), (root(sid) / "craft-conductor.toml").read_text(encoding="utf-8"), [x["text"] for x in rows(sid)]
before = now(); say(before[:3])
with held(root(sid) / "craft-conductor.toml", "Read"):
    r = rollback(sid, name); say(r)
    c.ok("refused: " + r["message"], not r["ok"] and "craft-conductor.toml is open in another program" in r["message"] and "left as it was" in r["message"], r)
    after = now()
    c.ok("the Mods page and the mods folder are as before the roll back", after == before, [(x, y) for x, y in zip(before, after) if x != y])
    c.ok("nothing left beside the server's folder", not replaced(sid), replaced(sid))
r = rollback(sid, name); say(r)
c.ok(f"the file closed: now it goes through: {r['message']}", r["ok"], r)
after = now(); say(after[:3])
import tarfile
with tarfile.open(bdir(sid) / name) as t: then = sorted(m.name.rsplit("/", 1)[1] for m in t if re.fullmatch(r"server/mods/[^/]+\.jar", m.name))
c.ok("and the mods and Minecraft are the backup's", after[1] == "1.21.10" and sorted(after[2]) == then != sorted(before[2]) and len(then) == 3, (after[:3], then))
with slot("1385"): start(sid); c.ok("the server starts on it", status(sid)["state"] == "running"); stop(sid)
c.done()
