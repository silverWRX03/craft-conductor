"""1331: a backup downloaded from the cloud stays in the list for a while, though it's older than the ones kept here."""
from c import *
c = Check(1331); sid = cloud_on("Test 1331", 32, keep=20); say(ui("await u.go(a.sid,'backups'); return await u.backupSettings({}, null, { keep: 3 })", sid=sid))
n = [backup_now(sid, f"w{i}")["backup"]["name"] for i in range(1, 5)]; r = cloud_settled(sid, n[1:]); say(r)
row = lambda r, x: next((l for l in r["cloud"] or [] if x in l), ""); here = lambda r, x: any(x in l for l in r["here"])
c.ok("four backups with 3 kept: the oldest is Cloud only", "Cloud only" in row(r, n[0]) and not here(r, n[0]) and all(here(r, x) for x in n[1:]), r)
j = ui("""await u.go(a.sid,'backups'); const row = page.locator('tr', { hasText: a.n }).last(); await row.getByRole('button', { name: 'Download' }).waitFor({ timeout: 60000 }); return u.job(() => row.getByRole('button', { name: 'Download' }).click())""", sid=sid, n=n[0]); say(j)
c.ok("Download: it's in the list", j["ok"] and here(brows(sid), n[0]), j); n.append(backup_now(sid, "w5")["backup"]["name"]); r = brows(sid); c.ok("after Back up now it's still in the list", here(r, n[0]), r["here"])
k = rollback(sid, n[0]); c.ok("and Restore… works on it: " + k["message"], k["ok"], k); r = brows(sid); say(r["here"])
n.append(backup_now(sid, "w6")["backup"]["name"]); mid = here(brows(sid), n[0]); n.append(backup_now(sid, "w7")["backup"]["name"]); cloud_settled(sid, n[-2:]); r = brows(sid)
c.ok(f"two more backups: after the third new one it's gone from the list (after the second it was {'still there' if mid else 'gone already'}), and still in the cloud", not here(r, n[0]) and row(r, n[0]), r); c.done()
