"""1330: a file dated 1975 and a server named in Hindi: the export has both whole, and the import brings the file."""
from c import *
import zipfile
c = Check(1330); NAME = "मेरा सर्वर"
sid = next((x["id"] for x in w().get("/api/hub")["servers"] if x["name"] == NAME), None)
if not sid:
    with slot("1330-make"): sid = new(NAME, "vanilla", "latest", 5)
local(sid); say(sid, prop(sid, "motd"), status(sid).get("motd")); f = sdir(sid) / "old.txt"; f.write_text("older than zip files", encoding="utf-8")
ps(f"(Get-Item '{f}').LastWriteTime = '1975-01-01'"); year = time.localtime(f.stat().st_mtime).tm_year; c.ok("old.txt is dated 1975", year in (1974, 1975), time.ctime(f.stat().st_mtime))
n = len(exports()); e = ui("await u.go(a.sid,'settings'); const r = await u.exportServer(); await u.shot('1330-export'); return [r, await page.locator('.card', { hasText: 'Move to another computer' }).first().innerText()]", sid=sid); say(e)
z = exports()[-1]
c.ok("the export is made: " + e[0]["message"], e[0]["ok"] and len(exports()) == n + 1, e)
c.ok("its file name has the whole name of the server: " + z.name, z.name.startswith(NAME + " ") and z.name in e[1], (z.name, e[1]))
with zipfile.ZipFile(z) as zf: hits = [(i.filename, i.date_time, zf.read(i)) for i in zf.infolist() if i.filename.endswith("old.txt")]
c.ok("old.txt is in it", len(hits) == 1 and hits[0][2] == b"older than zip files", hits)
r = ui("return await u.importServer(a.f)", f=z.name); say(r); new_id = r["id"]
g = new_id and sdir(new_id) / "old.txt"
c.ok("imported as another server, it has old.txt", new_id and new_id != sid and g.exists() and g.read_text() == "older than zip files", r)
c.ok("and the whole name", r.get("name", "").startswith(NAME), r)
c.done()
if new_id and not c.bad: delete(new_id); delete(sid)
