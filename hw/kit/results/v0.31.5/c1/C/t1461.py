"""1461: without the internet the Backups page shows the backups here at once, Looking… for the cloud, then that it didn't answer, with Try again; on again, Try again lists the copies (#843)."""
from c import *
c = Check(1461); sid = cloud_on(f"Test 1461-{time.strftime('%H%M')}", 34)
copied = [backup_now(sid, l)["backup"]["name"] for l in ("in1", "in2")]; cloud_settled(sid, copied); bset(sid, cloud=False, cloudKeep=10); never = backup_now(sid, "never")["backup"]["name"]; bset(sid, cloud=True, cloudKeep=10)
r = brows(sid); say("before, with the internet:", r); c.ok("a few backups, two of the three copied", len(r["here"]) == 3 and all(any(n in x for x in r["cloud"] or []) for n in copied) and not any(never in x for x in r["cloud"] or []), r)
with internet() as net:  # (the panel closed and opened with our proxy; then closed, the internet off, and opened)
    down(); net.off(); up()
    # one page, opened once, as a person does; the internet comes back when the box has said that the cloud didn't answer
    r = ui("""const look = () => page.evaluate(() => { const box = [...document.querySelectorAll('.card')].filter((c) => c.querySelector('h3') && /^\\s*In /.test(c.querySelector('h3').innerText)).pop(), ct = box && box.querySelector('table'), one = (x) => x.innerText.replace(/\\s*[\\n\\t]\\s*/g, ' | ');
  const t = [...document.querySelectorAll('table.backup-table')].find((x) => x !== ct), rows = t ? [...t.querySelectorAll('tbody tr')] : [];
  return { here: rows.map(one), restore: rows.filter((x) => [...x.querySelectorAll('button')].some((b) => b.innerText.trim() === 'Restore…' && !b.disabled && b.offsetParent)).length, box: box ? one(box) : '', listed: ct ? [...ct.querySelectorAll('tbody tr')].map(one) : [] }; });
await page.goto(process.env.C_BASE + '/#servers'); await page.waitForFunction(() => { try { return typeof api === 'function'; } catch (_) { return false; } }); await page.waitForTimeout(1500);
const at = Date.now(), s = () => Math.round((Date.now() - at) / 100) / 10; await page.evaluate((x) => { location.hash = '#s/' + x + '/backups'; }, a.sid);
const until = async (ok, ms) => { for (;;) { const l = await look(); if (ok(l) || s() * 1000 > ms) return { after: s(), ...l }; await page.waitForTimeout(200); } };
const first = await until((l) => l.here.length >= 3, 200000); await page.waitForTimeout(1500); const soon = { after: s(), ...await look() }; await u.shot('1461-looking');
const gaveUp = await until((l) => /Try again/.test(l.box), 400000); await u.shot('1461-no-answer');
require('fs').writeFileSync(a.mode, 'on'); await page.waitForTimeout(500); const pressed = s(); await page.locator('.card').filter({ has: page.locator('h3', { hasText: /^\\s*In / }) }).last().getByRole('button', { name: 'Try again', exact: true }).click();
const back = await until((l) => l.listed.length > 0, 600000); await page.waitForTimeout(1500); return { first, soon, gaveUp, pressed, back: { ...back, ...await look() } };""", sid=sid, mode=str(net.mode), timeout=1500)
    for k in ("first", "soon", "gaveUp", "back"): say(k, r[k])
    f, n, g, b = r["first"], r["soon"], r["gaveUp"], r["back"]; at, limit = f["after"], g["after"]
    c.ok(f"without the internet the three backups here show at once ({at} s), each with Restore…", len(f["here"]) == 3 and at < 5 and n["restore"] == 3, (at, n["here"], f"with a Restore… that can be pressed: {n['restore']}"))
    cells = [x for x in n["here"] if "Looking…" in x]; box = n["box"]; c.ok("the Cloud column says Looking… for those it doesn't know about", len(cells) == 3, n["here"]); c.ok("and the cloud's box says Looking…", "Looking…" in box, box)
    said = g["box"]; c.ok(f"after {limit} s (two minutes at most) the box says that the cloud didn't answer, with Try again", limit <= 125 and re.search("didn.t answer", said) and "Try again" in said, (limit, said))
    listed = b["listed"]; c.ok("the internet on again, Try again pressed: the copies are listed", len(listed) == 2 and all(any(x in l for l in listed) for x in copied), listed)
    col = [next((x for x in b["here"] if k in x), "") for k in copied]; c.ok("and the Cloud column says so", all("In Google Drive" in x for x in col), b["here"])
c.done("(The internet off for the program only, through a proxy of our own.)")
