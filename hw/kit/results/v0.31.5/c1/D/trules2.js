// trules.js as people do it: Settings reloaded (F5) a moment after it opened, and Settings opened in two windows at once, each just after a start of the server
const d = require('./d.js');
d.main(async () => {
  const sid = await d.make('Test 1220', 0); await d.stop(sid); d.take('D-rules');
  const shown = async (p) => { await p.locator('#main label.rule code').first().waitFor({ timeout: 40000 }); return p.locator('#main label.rule code').allInnerTexts(); }, look = async (p) => { await p.goto(`${d.BASE}/#s/${sid}/dashboard`); await p.waitForTimeout(500); await p.goto(`${d.BASE}/#s/${sid}/settings`); await p.reload(); return shown(p); };
  try {
    for (const ms of [400, 800, 1200]) { await d.start(sid); await d.sleep(3000); const p = await d.open(); await d.go(p, `#s/${sid}/settings`); await p.waitForTimeout(ms); await p.reload(); await p.waitForTimeout(8000); const a = await shown(p); await p.waitForTimeout(15000); const b = await look(p); d.log(`F5 ${ms} ms after Settings opened:`, a.length, 'rules; opened again 15 s later:', b.length, b.join(' ')); await d.shot(p, `rules-f5-${ms}`, true); await p.context().close(); await d.stop(sid); }
    await d.start(sid); await d.sleep(3000); const p = await d.open(), q = await d.open(); await Promise.all([p, q].map((x) => d.go(x, `#s/${sid}/settings`))); await p.waitForTimeout(23000); const b = await look(p); d.log('Settings opened in two windows at once; opened again 23 s later:', b.length, b.join(' ')); await d.shot(p, 'rules-two', true); await d.stop(sid);
    await d.start(sid); await d.sleep(3000); const c = await look(p); d.log('after a restart, one window:', c.length); await d.stop(sid);
  } finally { if ((await d.status(sid)).state !== 'stopped') await d.stop(sid); d.free('D-rules'); }
});
