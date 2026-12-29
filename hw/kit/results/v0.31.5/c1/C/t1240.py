"""1240: invite links stay as they are through a roll back; a modpack's update undone keeps the memory set meanwhile."""
from c import *
c = Check(1240); sid = "test-1240"
if not root(sid).exists():
    with slot("1240-make"): new("Test 1240", "fabric", "1.21.4", 14, modpack_version="uMz0cxHQ", modpack_name="Server Essentials (Fabric)")
local(sid); no_auto(sid)
def links(): return ui("await u.go(a.sid,'friends'); const r = await u.links(); return r", sid=sid)
def press(b, yes): return ui("await u.go(a.sid,'friends'); return await u.pressLinks(a.b, a.yes)", sid=sid, b=b, yes=yes)
def same(a, b): return [x["sum"] for x in a["links"]] == [x["sum"] for x in b["links"]] and bool(a["links"])
first = links(); say(first)
b = backup_now(sid, "links"); name = b["backup"]["name"]; say(b["message"])
newer = press("New links", "Make new links"); say(newer)
c.ok("New links: other links than before", newer["links"] and not same(first, newer), (first["links"], newer["links"]))
r = rollback(sid, name); say(r["message"]); now = links()
c.ok("rolled back: the Friends page still shows the newest links", r["ok"] and same(newer, now), (r, newer["links"], now["links"]))
code, jars, text = friend(sid, "newest"); c.ok("a friend can set up with them", code == 0 and len(jars) > 5, (code, jars, text[-900:]))
off = press("Stop these links", "Stop the links"); say(off)
r = rollback(sid, name); say(r["message"]); now = links(); say(now)
c.ok("stopped and rolled back again: they're still stopped", r["ok"] and "Make new links" in now["buttons"] and "Stop these links" not in now["buttons"], now)
# the update of the pack, with the memory changed meanwhile and its Java ended
pack = w().get("/api/modpack", sid=sid)["pack"]; say(pack); mem = settings(sid)["memory"]
def ended():
    """Java ended each time the server's Minecraft starts, until the job is over."""
    n = 0
    while (s := status(sid)).get("job"):
        for p in javas(sid): time.sleep(2); subprocess.run(["taskkill", "/F", "/PID", str(p)], capture_output=True, creationflags=NW); n += 1; say("ended Java", p)
        time.sleep(1)
    return n
with slot("1240"):
    r = ui("await u.go(a.sid,'updates'); return await u.packUpdate('1.0.8', false)", sid=sid); say(r)
    m = set_page(sid, Memory="3G"); say(m, status(sid).get("job"))
    c.ok("the memory changed on the Settings page while the update runs", settings(sid)["memory"] == "3G" and status(sid).get("job"), (m, settings(sid)["memory"], status(sid).get("job")))
    n = ended(); j = job(sid); say(j)
    c.ok(f"its Java was ended ({n} time(s)): the update fails and is undone: " + j.get("message", "")[:300], n and not j["ok"], j)
now = w().get("/api/modpack", sid=sid)["pack"]
c.ok("the pack is at its old version again", now.get("version") == pack.get("version") and now.get("name") == pack.get("name"), (pack, now))
c.ok(f"and the memory is what was set (it was {mem})", settings(sid)["memory"] == "3G" and mem != "3G", settings(sid)["memory"])
c.ok("the pack's old files are in the mods folder", any("0.14.3" in f for f in mods_files(sid)), mods_files(sid))
c.done("")
