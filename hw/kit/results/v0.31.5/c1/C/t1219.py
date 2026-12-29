"""1219: LuckPerms' open database in a backup, an export and an update's copy, all while the server runs; and restored."""
from c import *
import tarfile, zipfile
DB = "mods/luckperms/luckperms-h2-v2.mv.db"
sid = "test-1219"
c = Check(1219)
if not root(sid).exists():
    with slot("1219-make"): new("Test 1219", "fabric", "1.21.11", 0, mods=["luckperms", "ferrite-core"])
local(sid); no_auto(sid)
with slot("1219") as sl:
    start(sid)
    say(listed(sid)); line = ask(sid, "lp info", r"LuckPerms v[\d.]+", 60); c.ok("LuckPerms runs on the Fabric server", line, line)
    ask(sid, "lp creategroup testers", r"testers", 20)
    before = " ".join(cmd(sid, "lp listgroups", 4)); say(before)
    c.ok("a group of its own was made", "testers" in before)
    r = backup_now(sid, "running"); say(r); name = r["backup"]["name"]
    c.ok("Back up now while it runs: the backup is made", r["ok"] and "running" in name, r)
    with tarfile.open(bdir(sid) / name) as t: hits = [(m.name, m.size) for m in t.getmembers() if m.name.endswith("luckperms-h2-v2.mv.db")]
    c.ok("its file holds " + DB, len(hits) == 1 and hits[0][1] > 0, hits)
    e = ui("await u.go(a.sid,'backups'); return await u.exportServer()", sid=sid); say(e)
    zips = exports()
    c.ok("Export while it runs works", e["ok"] and zips, e)
    with zipfile.ZipFile(zips[-1]) as z: hits = [(i.filename, i.file_size) for i in z.infolist() if i.filename.endswith("luckperms-h2-v2.mv.db")]
    c.ok("the export holds the database too", len(hits) == 1 and hits[0][1] > 0, hits)
    sl.second()  # (the update's copy runs beside the server)
    u = ui("await u.go(a.sid,'updates'); const k = await u.check(); return [k, await u.rehearse(1)]", sid=sid, timeout=1500); say(u[0]["message"]); say(u[1])
    sl.drop(); rep = u[1].get("report") or {}
    c.ok("Test it on a copy first (Updates page): the copy is made and starts", rep.get("started") is True, u[1])
    c.ok("the server itself went on running meanwhile", status(sid)["state"] == "running")
    ask(sid, "lp creategroup later", r"later", 20); ask(sid, "lp deletegroup testers", r"testers", 20)
    changed = " ".join(cmd(sid, "lp listgroups", 4)); say(changed)
    stop(sid)
    r = rollback(sid, name); say(r)
    c.ok("restored: " + r["message"], r["ok"], r)
    start(sid)
    after = " ".join(cmd(sid, "lp listgroups", 4)); say(after)
    c.ok("after the restore LuckPerms loads with its groups (testers is back, later is gone)", "testers" in after and "later" not in after and "later" in changed, after)
    stop(sid)
c.done()
