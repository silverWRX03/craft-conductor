"""1437: scheduled backups every two minutes with the server off: one until something changes, its second copy made up for when the folder is back."""
from c import *
c = Check(1437); sid = "test-1437"; copies = D / "copies-1437"; D.mkdir(exist_ok=True); copies.mkdir(exist_ok=True); gone = D / "copies-1437-away"
if sid not in ids():
    with slot("1437-make"): new("Test 1437", "vanilla", "latest", 30)
local(sid); no_auto(sid); say(bset(sid, copy_to=copies, keep=40, copyKeep=40))
def sched(): return [b["name"] for b in backups(sid) if "scheduled" in b["name"]]
def said(want, since): return [e for e in activity(sid) if re.search(want, json.dumps(e, ensure_ascii=False)) and (e.get("time") or e.get("ts") or 1e12) >= since]
SKIP = r"skipped.*(off|isn't running).*nothing"
with slot("1437"): start(sid); time.sleep(3); stop(sid)
r = ui("""await u.go(a.sid,'schedule'); await page.locator('details.sched-advanced summary').click(); const d = page.locator('details.sched-advanced'); await d.locator('input').nth(1).fill('*/2 * * * *'); await d.getByRole('button', { name: 'Use these' }).click(); await page.waitForTimeout(500);
  const seen = (await u.toasts()).length; await page.getByRole('button', { name: /^Save/ }).first().click(); await page.waitForTimeout(3000); await u.shot('1437-schedule', true); return (await u.toasts()).slice(seen)""", sid=sid); say(r)
t0 = time.time(); had = sched(); time.sleep(375); n = [x for x in sched() if x not in had]; say(n)
c.ok("six minutes with the server off: one new backup labelled scheduled", len(n) == 1, n); place_ = next(copies.iterdir()); c.ok("it's in the second folder too", n and n[0] in files(place_), files(place_))
log = json.dumps(activity(sid), ensure_ascii=False); lines = re.findall(r"[^\"]*scheduled backup[^\"]*skipped[^\"]*", log, re.I); say(lines); c.ok("Activity says once that it was skipped: the server is off, and nothing has changed since that backup", len(lines) == 1 and re.search(r"nothing (has )?changed", lines[0]) and "off" in lines[0], lines)
had = sched(); say(set_page(sid, what={"adv:View distance": 7})); time.sleep(375); n = [x for x in sched() if x not in had]; c.ok("a setting changed: one new backup, then none", len(n) == 1, n)
copies.rename(gone); had = sched(); say(set_page(sid, what={"adv:View distance": 8})); time.sleep(375); n = [x for x in sched() if x not in had]; log = json.dumps(activity(sid), ensure_ascii=False); lines = re.findall(r"[^\"]*couldn't be copied[^\"]*", log); say(lines)
c.ok("the second folder renamed and a setting changed: a backup that couldn't be copied, said once", len(n) == 1 and len(lines) == 1, (n, lines)); gone.rename(copies); had = sched(); time.sleep(260)
c.ok("the folder has its name back: no new backup, but the copy is there now", sched() == had and n and n[0] in files(place_), (sched()[-3:], files(place_)[-3:]))
with slot("1437"): had = sched(); start(sid); time.sleep(260); k = [x for x in sched() if x not in had]; c.ok("the server on: a new backup every two minutes", len(k) == 2 or len(k) == 3, k); stop(sid)
before = len(backups(sid)); backup_now(sid, "hand1"); backup_now(sid, "hand2"); c.ok("Back up now twice with the server off: two backups", len(backups(sid)) == before + 2, len(backups(sid)) - before)
api_set(sid, schedule_backup=""); c.done("(The second folder is on drive D:.)")
