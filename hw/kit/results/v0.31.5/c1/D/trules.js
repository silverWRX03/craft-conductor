// Two looks at World tools at the same moment, just after a start: does a game rule go missing, and does it stay missing? (found with 1346)
const d = require('./d.js');
d.main(async () => {
  const sid = await d.make('Test 1220', 0); await d.stop(sid); d.take('D-rules'); const rows = [];
  const ids = async () => (await d.api.get('/api/world/tools', sid)).rules.map((r) => r.id);
  try {
    await d.start(sid); await d.sleep(3000); const all = await ids(); d.log('one look alone:', all.length, all.join(' ')); await d.stop(sid);
    for (const ms of [0, 60, 120, 200]) {
      await d.start(sid); await d.sleep(3000); const a = ids(); await d.sleep(ms); const [x, y] = await Promise.all([a, ids()]); await d.sleep(15000); const later = await ids(), miss = all.filter((r) => !later.includes(r)); rows.push({ ms, first: x.length, second: y.length, 'a look 15 s later': later.length, missing: miss }); d.log(rows.at(-1)); await d.stop(sid);
    }
    // as somebody does it: Settings opened, and reloaded (F5) right away
    await d.start(sid); await d.sleep(3000); const p = await d.open(); await d.go(p, `#s/${sid}/settings`); await p.waitForTimeout(150); await p.reload(); await p.waitForTimeout(7000); const n1 = await p.locator('#main label.rule code').allInnerTexts(); await p.waitForTimeout(15000); await p.reload(); await p.waitForTimeout(7000); const n2 = await p.locator('#main label.rule code').allInnerTexts(); d.log('the page, reloaded right away:', { rules: n1.length, 'reloaded again 20 s later': n2.length, missing: all.filter((r) => !n2.includes(r)) }); await d.shot(p, 'rules-page', true); await d.stop(sid);
  } finally { if ((await d.status(sid)).state !== 'stopped') await d.stop(sid); d.free('D-rules'); }
});
