// #825: nobody is shown as online once Minecraft has ended: its java ended (as in the Task Manager), the seconds before an automatic restart, Stop with a player on, stop typed in the console, Stop of a frozen java. node t825.js
const d = require('./d.js');
d.main(async () => {
  const sid = await d.make('Test 1220', 0), ev = []; await d.stop(sid); d.setProps(sid, { 'white-list': 'false' }); d.forBots(sid); const port = +d.props(sid)['server-port']; const page = await d.open();
  const shown = async () => {  // on the three pages, as the owner sees them
    await d.go(page, `#s/${sid}/dashboard`, true); await page.waitForTimeout(3000); const dash = (await d.text(page)).replace(/\s*\n\s*/g, ' / '); const card1 = (dash.match(/Connected Players \/ (\d+)/) || [])[1];
    await d.go(page, `#s/${sid}/players`, true); await page.waitForTimeout(3000); const on = ((await d.text(page)).match(/Online now \((\d+)\)/) || [])[1]; await d.go(page, '#servers', true); await page.waitForTimeout(3000); const card = ((await page.locator('.server-card', { hasText: 'Test 1220' }).innerText()).replace(/\s*\n\s*/g, ' / ').match(/(\d+) \/ \d+ players/) || [])[1]; return { dashboard: card1, players: on, card };
  };
  const none = (o) => Object.values(o).every((x) => x === undefined || x === '0'), up = async () => { await d.start(sid); const b = await d.bot('piet', port); await d.wait('piet is shown', async () => (await d.status(sid)).players.includes('piet'), 20, 300); return b; };
  const after = async (what) => { await d.stateIs(sid, 'stopped', 200); await d.sleep(8000); const s = await d.status(sid), o = await shown(); d.ok(`${what}: nobody is online on the stopped server`, s.players.length === 0 && none(o), { panel: s.players, ...o }); ev.push(`${what}: panel ${JSON.stringify(s.players)}, pages ${JSON.stringify(o)}`); };
  d.take('D-players'); const t = await d.api.get('/api/settings', sid); await d.api.post('/api/settings', { restart_on_crash: false }, sid);
  let b = await up(); const w = await shown(); d.ok('(while it runs the three pages show one player: the check can see it)', w.dashboard === '1' && w.players === '1' && w.card === '1', w); d.kill(d.javaPid(sid)); await after('java ended, no restart'); await d.shot(page, 'players-list', true); b.end && b.end();
  b = await up(); await d.api.post('/api/server/stop', {}, sid); await after('Stop with a player on'); b.end && b.end();
  b = await up(); await d.api.post('/api/command', { command: 'stop' }, sid); await after('stop typed in the console'); b.end && b.end();
  b = await up(); const fr = d.run('python', [`${d.D}/suspend.py`, 'suspend', String(d.javaPid(sid))]); if (!/suspend status 0\b/.test(fr)) throw new Error("java wasn't frozen: " + fr.trim()); await d.api.post('/api/server/stop', {}, sid); await after('Stop of a frozen java (ended by force)'); b.end && b.end();
  await d.api.post('/api/settings', { restart_on_crash: true }, sid); b = await up(); const pid = d.javaPid(sid), seen = []; d.kill(pid); const t0 = Date.now(); let gone = 0;
  while (Date.now() - t0 < 180000) { const s = await d.status(sid); if (!gone && !d.alive(pid)) gone = Date.now(); if (gone && s.state === 'running' && d.javaPid(sid) !== pid) break; if (gone && Date.now() - gone > 1500) seen.push([((Date.now() - gone) / 1000).toFixed(1), s.state, s.players.length]); await d.sleep(400); }
  const wrong = seen.filter((x) => x[2]); d.ok('before the automatic restart: nobody is online until it runs again', seen.length > 3 && !wrong.length, { looked: seen.length, wrong: wrong.slice(0, 4), first: seen[0], last: seen[seen.length - 1] }); ev.push(`before the automatic restart: looked ${seen.length} times from 1.5 s after java ended until it ran again, with a player shown ${wrong.length} times`); b.end && b.end();
  await d.idle(sid, 200); await d.stop(sid); d.free('D-players'); await d.api.post('/api/settings', { restart_on_crash: t.restart_on_crash !== false }, sid);
  d.result(825, ev.join('; ') + '.', { files: 't825.js, shots/players-list.png' });
});
