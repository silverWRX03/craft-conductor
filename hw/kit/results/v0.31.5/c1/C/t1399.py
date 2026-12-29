"""1399: Delete everything while something in the server's folder is open: nothing is deleted, and it's named; also for a server from a folder elsewhere."""
from c import *
import shutil
c = Check(1399)
def make():
    if "test-1399" not in ids():
        with slot("1399-make"): new("Test 1399", "vanilla", "latest", 20)
    backup_now("test-1399", "one")
make(); sid = "test-1399"; W = sdir(sid) / "world"
def whole(sid, folder, fp, bs): return sid in ids() and not differ(fp, fingerprint(folder)) and [b["name"] for b in backups(sid)] == bs
fp, bs = fingerprint(root(sid)), [b["name"] for b in backups(sid)]; c.ok("a stopped server with a world and a backup", (W / "level.dat").exists() and bs and status(sid)["state"] == "stopped", bs)
def tries(sid, folder, name, open_things):
    fp, bs = fingerprint(folder), [b["name"] for b in backups(sid)]
    for what, opener, names in open_things:
        h = opener()
        try: r = ui("return await u.deleteServer(a.sid, a.name)", sid=sid, name=name)
        finally: h.kill() if hasattr(h, "kill") else h.__exit__(None, None, None)
        time.sleep(1); say(what, "=>", r["said"])
        c.ok(f"{what}: it says that nothing was deleted and names it: {r['said'][:300]}", not r["gone"] and "nothing was deleted" in r["said"].lower() and any(n in r["said"] for n in names), r)
        d = differ(fp, fingerprint(folder)); c.ok(f"{what}: the server, its world and its backups are all still there", sid in ids() and not d and [b["name"] for b in backups(sid)] == bs, d[:10])
def opened(p): h = held(p, "None"); h.__enter__(); return h
big = max((p for p in W.rglob("*.mca")), key=lambda p: p.stat().st_size)
tries(sid, root(sid), "Test 1399", (("a command window in its folder", lambda: in_folder(root(sid)), [sid]), ("a command window in its server folder", lambda: in_folder(sdir(sid)), ["server"]), ("a command window in the world", lambda: in_folder(W), ["world"]), (f"a region file ({big.name}) open", lambda: opened(big), [big.name])))
folder = root(sid); r = ui("return await u.deleteServer(a.sid, a.name)", sid=sid, name="Test 1399"); say(r["said"])
c.ok("closed, and Delete again: the server, its folder and its backups are gone, and it's off the list", r["gone"] and not folder.exists() and sid not in ids(), (r, folder.exists() and [p.name for p in folder.iterdir()]))
# a server from a folder elsewhere, with other files of mine beside it
make(); there = D / "elsewhere-1399"; D.mkdir(exist_ok=True); down(); shutil.move(str(root("test-1399")), str(there)); (there / "my notes.txt").write_text("mine"); (there / "photos").mkdir(); (there / "photos" / "a.txt").write_text("mine too")
sid = add_elsewhere(there); c.ok("a server from a folder elsewhere is on the list", sid, {i: x.get("folder") for i, x in ids().items()})
name = ids()[sid]["name"]; W = there / "server" / "world"; big = max((p for p in W.rglob("*.mca")), key=lambda p: p.stat().st_size)
# (not in the outer folder: that one stays, with my own files in it, so a window open there keeps nothing from being deleted: seen in run 52399201039)
tries(sid, there, name, (("elsewhere, a command window in its server folder", lambda: in_folder(there / "server"), ["server"]), ("elsewhere, a region file open", lambda: opened(big), [big.name])))
r = ui("return await u.deleteServer(a.sid, a.name)", sid=sid, name=name); say(r["said"]); left = sorted(p.relative_to(there).as_posix() for p in there.rglob("*")) if there.exists() else []
c.ok("elsewhere, closed and deleted: the server and its backups are gone, my own files stay", r["gone"] and sid not in ids() and left == ["my notes.txt", "photos", "photos/a.txt"], (r, left))
c.done()
if not c.bad: shutil.rmtree(there, ignore_errors=True)
