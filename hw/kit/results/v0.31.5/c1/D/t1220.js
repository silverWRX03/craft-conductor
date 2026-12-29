// 1220: a frozen Minecraft (its java suspended) can still be stopped, and started again. node t1220.js
const d = require('./d.js');
const see = async () => {
  const sid = await d.make('Test 1220', 0); d.take('D-1220');
  await d.start(sid); const pid = d.javaPid(sid);
  const page = await d.open(); await d.go(page, `#s/${sid}/console`);
  const fr = d.run('python', [`${d.D}/suspend.py`, 'suspend', String(pid)]); d.log(fr.trim()); if (!/suspend status 0\b/.test(fr)) throw new Error("java wasn't frozen, so nothing can be said: " + fr.trim());
  const box = page.getByLabel('Server command'), long = 'say ' + 'x'.repeat(4000); let n = 0, said = '';
  const t = Date.now();
  while (n < 400 && !said && Date.now() - t < 240000) {
    await box.fill(long); await d.press(page, 'Send'); n++; await page.waitForTimeout(250);
    said = (await d.seen(page, false)).find((x) => /console|frozen/i.test(x)) || '';
  }
  d.log(`after ${n} commands, ${((Date.now() - t) / 1000).toFixed(0)} s:`, said || '(nothing said)');
  await d.shot(page, '1220-frozen');
  const ts = Date.now(); await page.click('#btn-stop'); const q = await d.answer(page, 'Stop', 2000); d.log('question:', q);
  await d.stateIs(sid, 'stopped', 300).catch((e) => d.log(e.message)); const took = Math.round((Date.now() - ts) / 1000);
  await page.waitForTimeout(3000); const pill = await d.pill(page), msgs = await d.seen(page);
  const java = d.alive(pid);
  await d.shot(page, '1220-stopped');
  await page.click('#btn-start'); await d.stateIs(sid, 'running', 240); await page.waitForTimeout(2500);
  const again = await d.pill(page), pid2 = d.javaPid(sid);
  await d.stop(sid);
  // a player on, Restart after crashes off, its java ended: the Dashboard, the Players page and the server list, open meanwhile and not reloaded
  const kept = (await d.api.get('/api/settings', sid)).restart_on_crash; let online, gone, goneIn; d.setProps(sid, { 'white-list': 'false' }); d.forBots(sid); await d.api.post('/api/settings', { restart_on_crash: false }, sid);
  try {
    await d.start(sid); const bot = await d.bot('piet', +d.props(sid)['server-port']); const pages = { dashboard: `#s/${sid}/dashboard`, players: `#s/${sid}/players`, list: '#servers' }, tabs = {}; for (const [k, h] of Object.entries(pages)) { tabs[k] = await d.open(); await d.go(tabs[k], h); }
    const card = async (tab) => (await tab.locator('.server-card').filter({ hasText: 'Test 1220' }).first().innerText()).replace(/\s*\n\s*/g, ' / ');
    const look = async () => { const dash = await d.text(tabs.dashboard), pl = await d.text(tabs.players), li = await card(tabs.list); return { dashboard: { row: await tabs.dashboard.locator('.prow').count(), nobody: /Nobody online right now/.test(dash) }, players: (/Online now \(([^)]*)\)/.exec(pl) || [])[1], list: (/(\S+) \/ \d+ players/.exec(li) || [])[1], card: li.slice(0, 160) }; };
    const none = (x) => x.dashboard.row === 0 && x.dashboard.nobody && x.players === '0' && (x.list === '0' || x.list === undefined);
    online = await d.wait('all three show the player', async () => { const x = await look(); return x.dashboard.row === 1 && x.players === '1' && x.list === '1' && x; }, 40, 1000).catch(async () => look()); d.log('with the player on:', online);
    const t1 = Date.now(); d.kill(d.javaPid(sid)); gone = await d.wait('all three show nobody', async () => { const x = await look(); return none(x) && x; }, 60, 500).catch(async () => look()); goneIn = Math.round((Date.now() - t1) / 1000); await d.sleep(6000); gone = await look(); d.log(`its java ended; ${goneIn} s later, and 6 s after that:`, gone); for (const k of Object.keys(tabs)) await d.shot(tabs[k], `1220-ended-${k}`); bot.end && bot.end();
  } finally { if ((await d.status(sid)).state !== 'stopped') await d.stop(sid).catch(() => null); await d.api.post('/api/settings', { restart_on_crash: kept }, sid); }
  d.free('D-1220');
  return { online, gone, goneIn, n, said, took, pill, msgs: msgs.slice(-2), java, again, newJava: pid2 !== pid && !!pid2 };
};
const judge = (o) => {
  d.ok("the page says the server isn't reading its console and may be frozen", /isn't reading its console/.test(o.said) && /frozen/.test(o.said), o.said);
  d.ok('Stop: stopped after about two minutes', o.pill === 'stopped' && o.took > 60 && o.took < 200, `${o.took} s, "${o.pill}", ${JSON.stringify(o.msgs)}`);
  d.ok('its java is gone', o.java === false, o.java);
  d.ok('Start works again', o.again === 'running' && o.newJava === true, `"${o.again}", a new java: ${o.newJava}`);
  const on = o.online || {}, off = o.gone || {};
  d.ok('with a player on, the Dashboard, the Players page and the server list show one', (on.dashboard || {}).row === 1 && on.players === '1' && on.list === '1', on);
  d.ok("its java ended: the Dashboard shows nobody online", (off.dashboard || {}).row === 0 && off.dashboard.nobody === true, off.dashboard); d.ok('the Players page too', off.players === '0', off.players); d.ok('the server list too', !!off.card && (off.list === '0' || off.list === undefined), off.card);
  return d.result(1220, `Real vanilla 26.1.2, java suspended (NtSuspendProcess). After ${o.n} commands of 4,000 letters typed in the console: "${o.said}". Stop: "${o.pill}" after ${o.took} s, java ${o.java ? 'STILL THERE' : 'gone'}. Start: "${o.again}". A player on (Dashboard ${(on.dashboard || {}).row}, Players page ${on.players}, list ${on.list}), its java ended with Restart after crashes off: Dashboard ${(off.dashboard || {}).nobody ? '"Nobody online right now."' : 'still a player'}, Players page "Online now (${off.players})", server list "${off.card}".`, { files: 't1220.js, shots/1220-frozen.png, shots/1220-stopped.png' });
};
d.main(() => d.judged(1220, see, judge, {
  'nothing said about the console': (o) => { o.said = ''; }, 'still stopping': (o) => { o.pill = 'stopping'; }, 'stopped only after 290 s': (o) => { o.took = 290; }, 'its java still runs': (o) => { o.java = true; },
  "Start doesn't bring it up": (o) => { o.again = 'stopped'; }, 'the Dashboard keeps the player': (o) => { o.gone.dashboard = { row: 1, nobody: false }; }, 'the Players page keeps the player': (o) => { o.gone.players = '1'; }, 'the server list keeps the player': (o) => { o.gone.list = '1'; }, 'a value missing': (o) => { delete o.again; } }));
