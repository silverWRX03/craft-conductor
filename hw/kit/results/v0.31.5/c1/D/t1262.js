// 1262: [client] written as one line, and as dotted keys: new links, a roll back, the list, Settings and the Mods page still work.
const d = require('./d.js');
const readClient = (sid) => { const s = d.fs.readFileSync(d.toml(sid), 'utf8'); return s; };
d.main(async () => {
  const sid = await d.make('Test 1262', 1, { loader: 'fabric' }); await d.stop(sid); const ev = [];
  const kept = `${d.dir(sid)}/toml-before-1262.txt`; if (!d.fs.existsSync(kept)) d.fs.copyFileSync(d.toml(sid), kept);  // (from a try before that was cut off: the file as it was then)
  const original = d.fs.readFileSync(kept, 'utf8'); if (/^client[ .=]/m.test(original)) throw new Error('not the file as it was: ' + kept);
  try {
  for (const [what, lines] of [['one line', 'client = { enabled = true, mods = ["sodium"] }'], ['two dotted lines', 'client.enabled = true\nclient.mods = ["sodium"]']]) {
    d.log('=====', what); d.log(d.kit('down', 'D'));
    // take out [client] and the lines under it (up to the next heading), whatever was written before by this test
    let s = original.split(/\r?\n/), at = s.findIndex((l) => /^\s*\[client\]/.test(l)), end = at < 0 ? -1 : s.findIndex((l, i) => i > at && /^\s*\[/.test(l));
    if (at >= 0) s.splice(at, (end < 0 ? s.length : end) - at);  // (a new server's file has none before its first link)
    const first = s.findIndex((l) => /^\s*\[/.test(l)); s.splice(first, 0, ...lines.split('\n'), '');
    d.fs.writeFileSync(d.toml(sid), s.join('\n')); d.up();
    const page = await d.open(); await d.go(page, `#s/${sid}/friends`, true); await page.waitForTimeout(3500);
    const links = async () => page.locator('#main .invite input').evaluateAll((x) => x.map((i) => i.value));
    const newLinks = async () => { await d.seen(page); await page.locator('#main').getByRole('button', { name: /^(New links|Make new links)$/ }).first().click(); await d.answer(page, 'Make new links'); await page.waitForTimeout(3500); return { l: await links(), said: await d.seen(page) }; };
    const l0 = await links(), a = await newLinks(); d.log('links', l0.length, a.l.length, a.said); await d.shot(page, `1262-friends-${what.split(' ')[0]}`);
    d.ok(`${what}: New links makes new ones`, a.l.length && a.l[0] !== l0[0] && a.said.some((x) => /New links made/.test(x)), a.said);
    await d.go(page, `#s/${sid}/backups`); const before = (await d.api.get('/api/backups', sid)).backups.map((b) => b.name); await page.getByRole('button', { name: 'Back up now' }).click(); await page.waitForTimeout(1500); await d.idle(sid);
    const b = (await d.api.get('/api/backups', sid)).backups.find((x) => !before.includes(x.name)); d.log('backup', b.name); await page.waitForTimeout(2500);
    await d.go(page, `#s/${sid}/friends`); await page.waitForTimeout(2500); const c = await newLinks(); d.ok(`${what}: New links again`, c.l[0] && c.l[0] !== a.l[0], c.said);
    await d.go(page, `#s/${sid}/backups`); await page.waitForTimeout(1500); await d.seen(page);
    const row = page.locator('#main tr', { hasText: b.name }); await (await row.count() ? row.first() : page.locator('#main tbody tr').first()).getByRole('button', { name: 'Restore…' }).click();
    await page.locator('#restore-choice, [aria-labelledby=restore-choice-title]').getByRole('button', { name: /whole server/ }).click();
    const q = await d.answer(page, /^(Roll back|Restore)$/, 5000); d.log('question:', q); await page.waitForTimeout(2000); await d.idle(sid, 300); await page.waitForTimeout(3000);
    const said = await d.seen(page); d.log('roll back said', said); await d.shot(page, `1262-rolledback-${what.split(' ')[0]}`);
    d.ok(`${what}: rolled back`, (await d.status(sid)).last_job.ok, (await d.status(sid)).last_job.message);
    await d.go(page, '#servers'); await page.waitForTimeout(2500); const card = await d.text(page, '.server-card:has-text("Test 1262")');
    d.ok(`${what}: still in the list`, /Test 1262/.test(card) && !/unavailable/.test(card), card);
    await d.go(page, `#s/${sid}/settings`); await page.waitForTimeout(2000); d.ok(`${what}: its settings open`, await page.locator('#main form').getByText('Port players connect to').count() > 0);
    await d.go(page, `#s/${sid}/friends`); await page.waitForTimeout(3500); const now = await links(); d.ok(`${what}: the Friends page shows the newest links`, now[0] === c.l[0], now[0] === a.l[0] ? 'the older ones' : '');
    await d.go(page, `#s/${sid}/mods`); await page.waitForTimeout(3000); await d.press(page, 'Manage Mods'); const dr = page.locator('.mod-manager-drawer'); await dr.locator('.side-pill.side-players').click(); await page.waitForTimeout(800); const names = await dr.locator('.mod-manager-row .mod-manager-name strong').allInnerTexts(); await dr.locator('.side-pill.side-server').click(); await page.waitForTimeout(600); const srv = await dr.locator('.mod-manager-row .mod-manager-name strong').allInnerTexts(); await dr.locator('.side-pill.side-players').click(); await page.waitForTimeout(500); await d.shot(page, `1262-mods-${what.split(' ')[0]}`, true);
    d.ok(`${what}: sodium is under Players on the Mods page`, names.length === 1 && /^sodium$/i.test(names[0]) && !srv.some((x) => /sodium/i.test(x)), { players: names, server: srv });
    ev.push(`${what}: new links twice, backup ${b.name}, "${said.filter((x) => /back|restor/i.test(x)).slice(-1)}"`);
    await page.context().close();
  }
  } finally { d.kit('down', 'D'); d.fs.writeFileSync(d.toml(sid), original); d.fs.rmSync(kept); d.up(); }
  d.result(1262, `Fabric 26.1.2 server; its [client] part rewritten by hand with Craft Conductor closed, then on the pages: ${ev.join('; ')}. After it: in the list, settings open, the newest links shown, sodium under Players.`, { files: 't1262.js, shots/1262-*.png' });
});
