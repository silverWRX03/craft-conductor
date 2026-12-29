// 1239: Allow on a friend's request while the server starts: try again in a moment, the request stays; later it lets them in.
const d = require('./d.js'), https = require('node:https');
// (bots' names in small letters: with online-mode off, Minecraft's own whitelist and op commands look a name up in small letters and give it another id)
const ask = (url, name) => new Promise((ok, no) => { const r = https.request(url + '/request', { method: 'POST', rejectUnauthorized: false, headers: { 'Content-Type': 'application/json' } }, (x) => { let b = ''; x.on('data', (c) => { b += c; }); x.on('end', () => ok(b)); }); r.on('error', no); r.end(JSON.stringify({ name })); });
d.main(async () => {
  const sid = await d.make('Test 1220', 0); await d.stop(sid); d.setProps(sid, { 'white-list': 'true', 'enforce-whitelist': 'true' });
  const token = await d.linkToken(sid);
  const name = 'friend1239'; await d.api.post('/api/players/action', { action: 'whitelist-remove', name }, sid).catch(() => null);
  d.log('asked:', await ask(`https://127.0.0.1:${d.SHARE}/join/${token}`, name));
  const page = await d.open(); await d.go(page, `#s/${sid}/players`); const req = page.locator('#main .card', { hasText: 'Asking to join' });
  await req.waitFor(); d.log(await d.text(page, '#main .card')); await d.seen(page);
  d.take('D-1239'); const port = d.props(sid)['server-port'];
  await page.click('#btn-start'); await d.wait('starting', async () => (await d.status(sid)).state === 'starting', 60, 100);
  await req.getByRole('button', { name: 'Allow' }).click(); const during = (await d.status(sid)).state; await page.waitForTimeout(700);
  const said = await d.seen(page); await d.shot(page, '1239-starting');
  d.ok('says to try again in a moment', said.some((x) => /try again in a moment/.test(x)), `${during}: ${said.join(' | ')}`);
  await page.waitForTimeout(500); d.ok('the request stays', (await d.api.get('/api/join-requests', sid)).requests.some((r) => r.name === name) && await req.count() > 0);
  await d.stateIs(sid, 'running', 240);
  const no = await d.bot(name, +port).then((b) => { b.quit(); return 'joined'; }, (e) => e.message); d.ok("before it's allowed the friend can't join", /whitelist/i.test(no), no);
  await d.seen(page); await req.getByRole('button', { name: 'Allow' }).click(); await page.waitForTimeout(2000);
  const said2 = await d.seen(page); d.log('allowed:', said2); await d.shot(page, '1239-allowed');
  d.ok('the request is gone', !(await d.api.get('/api/join-requests', sid)).requests.length);
  const b = await d.bot(name, +port).catch((e) => e); d.ok('the friend can join', !(b instanceof Error), b.message || 'joined'); if (b.quit) b.quit();
  await d.stop(sid); d.setProps(sid, { 'white-list': 'false', 'enforce-whitelist': 'false' }); d.free('D-1239');
  d.result(1239, `Whitelist on, a request from ${name} waiting (sent with the invite's own address, as the friend's program does). Start, then Allow on the Players page while the server was ${during}: "${said.join(' / ')}", the request stayed. Once running: the bot was refused ("${no}"), Allow said "${said2.join(' / ')}", and then the bot ${b.quit ? "joined" : `was refused (${b.message})`}.`,
    { not_seen: "Discord's /whitelist during a start (needs a real Discord bot)", status: d.checks.some((c) => !c.good) ? 'fail' : 'blocked', files: 't1239.js, shots/1239-starting.png, 1239-allowed.png' });
});
