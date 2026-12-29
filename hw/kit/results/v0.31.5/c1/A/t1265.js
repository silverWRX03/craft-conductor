// 1265: playit.gg, a mod that doesn't fit (a real one for Minecraft 1.20.1 on 26.1.2); the whitelist question at every try; off after a restart of Craft Conductor.
const { run, slot, quiet, log, fs, check, verdict, panel, open, A, has, short } = require('./lib.js');
const ASKS = [(x) => has(x, 'Make the server with the whitelist off?'), 'Your server is ready'], asked = (c) => c.asked || JSON.stringify(c);
const P = require('./lib.js').ports(1);
run('1265', async (u) => {
  const { page } = u, OLD = A + '/packs/old/lithium-1.20.1.jar', wl = async () => ({ ticked: await u.whitelist() });
  if (!fs.existsSync(OLD)) { fs.mkdirSync(A + '/packs/old', { recursive: true }); const vs = await (await fetch('https://api.modrinth.com/v2/project/lithium/version?loaders=%5B%22fabric%22%5D&game_versions=%5B%221.20.1%22%5D')).json(); fs.writeFileSync(OLD, Buffer.from(await (await fetch(vs[0].files[0].url)).arrayBuffer())); }
  await u.newServer(); await u.type('Fabric'); await u.version('26.1.2'); await u.localMod(OLD); await u.fill({ name: 'Test 1265', port: P[0] }); await u.advanced(); await u.shot('t1265-form', page, true);
  check('how friends reach it, as the page starts', await page.evaluate(() => ({ friends: setupState.friends, reach: setupState.reach })), (x) => x.friends && x.reach === 'playit', { friends: true, reach: 'local' }); check('the whitelist at first', await wl(), (x) => x.ticked, { ticked: false });
  await u.ready(); quiet(); slot.take('1265'); const { id, ...r } = await u.make(); slot.free('1265'); await u.settle(); await u.shot('t1265-failed'); check('setup with the mod that doesn\'t fit', { ok: r.ok, message: short(r.message) }, (x) => x.ok === false, { ok: true, message: '' });
  await u.whitelist(false); await u.unmod('lithium'); let c = await u.create(); await u.shot('t1265-asks'); check('unticked, the mod off, Create my server: asked', asked(c), ...ASKS);
  await page.getByRole('button', { name: 'Keep it on', exact: true }).click(); await page.waitForTimeout(2500); const s = await u.status(id);
  check('Keep it on: the server', { 'still to be set up': s.setup_pending, job: s.job ? s.job.name : 'none', state: s.state }, (x) => x['still to be set up'] && x.job === 'none' && x.state === 'stopped', { 'still to be set up': true, job: 'set up server', state: 'stopped' }); check('Keep it on: the whitelist', await wl(), (x) => x.ticked, { ticked: false }); await u.shot('t1265-kept');
  await u.whitelist(false); c = await u.create(); check('unticked, pressed again: asked', asked(c), ...ASKS);
  quiet(); slot.take('1265'); await page.getByRole('button', { name: 'Make it with the whitelist off', exact: true }).click(); const e = await u.setupEnd(id); check('Make it with the whitelist off', { ok: e.ok, message: e.message }, (x) => x.ok === true && has(x.message, 'your server is ready'), { ok: false, message: '' });
  const st = await u.running(id); check('started', { state: st.state, 'white-list': u.props(id)['white-list'] }, (x) => x.state === 'running' && x['white-list'] === 'false', { state: 'running', 'white-list': 'true' }); await u.stop(id); slot.free('1265');
  await u.browser.close(); panel.down(); await panel.up(); const v = await open();
  try {
    const t = await v.page_text(`#s/${id}/players`); await v.shot('t1265-reopened'); check('closed and reopened: server.properties, and the Players page\'s words on it', { 'white-list': v.props(id)['white-list'], page: (t.match(/[^\n]*whitelist[^\n]*/ig) || []).slice(0, 4) }, (x) => x['white-list'] === 'false' && x.page.length > 0, { 'white-list': 'true', page: ['Whitelist'] });
    verdict(1265, `the real Lithium for Minecraft 1.20.1 as a file of my own on Fabric 26.1.2`, '', 't1265.js, t1265-*.png'); await v.remove(id);
  } finally { await v.close().catch(() => {}); }
});
