"""1455: with the Backups page open the first copies to the cloud are made and listed at the same moment: one folder there, every copy in both lists (#819)."""
from c import *
c = Check(1455); sid = cloud_on(f"Test 1455-{time.strftime('%H%M')}", 33)  # (a name no server here had before: one of a deleted server met #839)
inn = lambda r, n: [x for x in r["here"] if n in x and "In Google Drive" in x]; below = lambda r, n: [x for x in r["cloud"] or [] if n in x]
def lists(when, r, names): c.ok(f"{when}: all {len(names)} say In Google Drive", all(len(inn(r, n)) == 1 for n in names), r["here"]); c.ok(f"{when}: and all {len(names)} are under In Google Drive below, once each", all(len(below(r, n)) == 1 for n in names), r["cloud"])
def on_open_page(labels, had=()):
    """Back up now for each label, one after the other, on one page that stays open and is never loaded again, until both lists have them all (or 3 minutes are over)."""
    r = ui("""await u.go(a.sid, 'backups'); await page.waitForTimeout(1500); const out = []; for (const l of a.labels) { const r = await u.backup(l); out.push(r.backup.name); }
      const all = [...a.had, ...out], at = Date.now(); let r, rows = null, both = null;
      while (Date.now() - at < 180000) { r = await u.backupRows(); const s = Math.round((Date.now() - at) / 1000); if (rows === null && all.every((n) => r.here.some((x) => x.includes(n) && x.includes('In Google Drive')))) rows = s; if (rows !== null && all.every((n) => (r.cloud || []).some((x) => x.includes(n)))) { both = s; break; } }
      return { out, r, rows, both };""", sid=sid, labels=labels, had=list(had)); say(f"on the open page: every row said In Google Drive {r['rows']} s after the last backup, the list below had them all after {r['both']} s"); return r["out"], r["r"]
n, r = on_open_page(["p1", "p2", "p3"]); c.ok("Back up now three times with the page open: three backups", len(set(n)) == 3, n); lists("the page kept open", r, n)
down(); up(); lists("closed and opened", cloud_settled(sid, n), n)
more, r = on_open_page(["p4"], n); n += more; lists("after the fourth, the page kept open", r, n); lists("and on a page opened anew", cloud_settled(sid, n), n)
c.done("The folders in the Drive itself were not looked at by this script.")
