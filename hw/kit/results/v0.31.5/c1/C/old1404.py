"""The Test 1404 that 0.31.5's earlier build left with its copies split up in the cloud: all of them listed again, an older one downloads, a new one is listed too (#819)."""
from c import *
c = Check("1404-old", "old1404.py"); sid = "test-1404"; r = brows(sid); say(r); b = {k: next(x["name"] for x in backups(sid) if x["name"].endswith(f"-{k}.tar.gz")) for k in ("b1", "b2", "b3")}
row = lambda r, x: next((l for l in r["cloud"] or [] if x in l), ""); here = lambda r, x: any(x in l for l in r["here"])
c.ok("the page lists all three again", all(row(r, x) for x in b.values()), r["cloud"])
say(ui("await u.go(a.sid,'backups'); return await u.backupSettings({}, null, { keep: 3 })", sid=sid)); n = backup_now(sid, "b4")["backup"]["name"]; r = cloud_settled(sid, [n]); say(r)
c.ok("a new backup: In Google Drive, and in the list there with the three", "In Google Drive" in next(x for x in r["here"] if n in x) and all(row(r, x) for x in [n, *b.values()]), r)
c.ok("with 3 kept here b1 is Cloud only", "Cloud only" in row(r, b["b1"]) and not here(r, b["b1"]), r)
j = ui("""await u.go(a.sid,'backups'); const row = page.locator('tr', { hasText: a.n }).last(); await row.getByRole('button', { name: 'Download' }).waitFor({ timeout: 60000 }); return u.job(() => row.getByRole('button', { name: 'Download' }).click())""", sid=sid, n=b["b1"]); say(j)
f = bdir(sid) / b["b1"]; same = D / "copies-1404" / "test-1404-2" / b["b1"]; r = brows(sid)
import tarfile
def whole(): 
    with tarfile.open(f) as t: return len([m for m in t if m.isfile() and t.extractfile(m).read() is not None])
c.ok("Download of b1: it's here again and can be read to its end", j["ok"] and here(r, b["b1"]) and f.is_file() and whole() > 5, (j, f.stat().st_size if f.is_file() else None)); k = rollback(sid, b["b1"]); c.ok("and Restore… works on it: " + k["message"], k["ok"], k); c.done()
