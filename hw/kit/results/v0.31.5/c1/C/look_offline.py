"""What the Backups page shows, second by second, with the internet off for the program only: a backup made then, the page opened, and again after closing and opening. (DRIVE=1 python look_offline.py [server])"""
from c import *
if not DRIVE: raise SystemExit("needs the signed-in copy: DRIVE=1")
sid = sys.argv[1] if len(sys.argv) > 1 else "test-1328r1"
def watch(x, shot, seconds=240):
    r = ui("""const asks = []; const mine = (q) => /backups/.test(q.url()) && /api/.test(q.url()); const at0 = Date.now();
page.on('request', (q) => { if (mine(q)) asks.push({ q, url: q.url().replace(/^.*\\/api/, '/api'), from: Date.now(), to: 0, how: 'open' }); });
page.on('requestfinished', async (q) => { const y = asks.find((z) => z.q === q); if (y) { y.to = Date.now(); y.how = String((await q.response()).status()); } }); page.on('requestfailed', (q) => { const y = asks.find((z) => z.q === q); if (y) { y.to = Date.now(); y.how = 'failed ' + (q.failure() || {}).errorText; } });
await u.go(a.sid, 'backups'); const from = Date.now(), seen = []; let last = '', shots = 0;
while (Date.now() - from < a.s * 1000) {
  const s = await page.evaluate((x) => { const row = [...document.querySelectorAll('table.backup-table tbody tr')].find((r) => r.innerText.includes(x)); const box = [...document.querySelectorAll('.card')].filter((c) => c.querySelector('h3') && /^\\s*In /.test(c.querySelector('h3').innerText)).pop();
    return { rows: document.querySelectorAll('table.backup-table tbody tr').length, row: row ? row.innerText.replace(/\\s*[\\n\\t]\\s*/g, ' | ').split('|').slice(4).join('|').trim() : 'no such row', box: box ? box.innerText.replace(/\\s+/g, ' ').slice(0, 260) : 'no such box' }; }, a.x);
  const k = JSON.stringify(s); if (k !== last) { last = k; seen.push([Math.round((Date.now() - from) / 1000), s]); await u.shot(a.shot + '-' + (++shots)); }
  await page.waitForTimeout(1000); }
return { seen, asks: asks.map((y) => [y.url, Math.round((y.from - from) / 1000), y.to ? Math.round((y.to - from) / 1000) : null, y.how]) };""", sid=sid, x=x, shot=shot, s=seconds, timeout=seconds + 300)
    for t, s in r["seen"]: say(f"  {t} s after the page was there: {s['rows']} rows; the backup's row: {s['row']}; the cloud's box: {s['box']}")
    for z in r["asks"]: say("  asked:", z)
with internet() as net:
    say("the internet on, for comparison"); x = backup_now(sid, "on")["backup"]["name"]; watch(x, "offline-0", 40)
    net.off(); x = backup_now(sid, "off")["backup"]["name"]; say("the internet off:", x); watch(x, "offline-1")
    down(); up(); say("closed and opened, still off"); watch(x, "offline-2")
    net.on(); say("on again"); watch(x, "offline-3", 60)
