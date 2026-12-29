// 1297: a pack with two settings files and a packed mod that stops Minecraft; the pack taken off after a restart of Craft Conductor.
const { run, slot, quiet, log, fs, check, verdict, panel, SERVERS, open, has, same } = require('./lib.js');
const PACKS = ['config/cc-a.toml', 'config/cc-b.toml', 'mods/cc-packed-stopper-1.0.0.jar'], MINE = 'name = "a"\nvalue = "changed by me"\n';
const P = require('./lib.js').ports(1);
run('1297', async (u) => {
  await u.newServer(); await u.type('Fabric');
  const line = await u.pack('cc-test files', 'CC-Test Files Pack', '1.0.0'); log('pack:', line);
  await u.fill({ name: 'Test 1297', port: P[0] });
  await u.ready(); quiet(); slot.take('1297'); const { id, ...r } = await u.make(); slot.free('1297');
  check('setup fails', { ok: r.ok, pending: r.pending, message: r.message.split('\n')[0] }, (x) => x.ok === false && x.pending === true, { ok: true, pending: false, message: '' });
  await u.settle(); await u.shot('t1297-failed');
  check('what the page says, over the packed mod', (await u.failBox()).slice(0, 260), (x) => has(x, "setup didn't finish", 'CC Packed Stopper stopped the server'), "Setup didn't finish: no internet");
  const S = u.server(id), there = () => PACKS.filter((f) => fs.existsSync(`${S}/${f}`));
  check('of the pack\'s own files, in the server\'s folder', there(), (x) => same(x, PACKS), PACKS.slice(1));
  fs.writeFileSync(S + '/config/cc-a.toml', MINE);
  await u.browser.close(); panel.down(); await panel.up(); const v = await open();
  try {
    await v.go(`#s/${id}/setup`); await v.page.getByRole('button', { name: 'Create my server', exact: true }).waitFor(); await v.settle(3000);
    check('reopened: the pack that\'s chosen', await v.packShown(), (x) => has(x, 'CC-Test Files Pack', '1.0.0'), 'another pack 1.0.0');
    const listed = await v.page.evaluate(() => setupState.localMods.map((m) => m.name)), rows = await v.managed(); await v.shot('t1297-reopened');
    check('reopened: Manage Mods\' rows, and the files of my own', { rows, own: listed }, (x) => x.rows.length > 0 && !x.own.length && !x.rows.some((n) => has(n, 'stopper')), { rows: ['Lithium', 'CC Packed Stopper'], own: ['cc-packed-stopper-1.0.0.jar'] });
    await v.noPack(); await v.version('26.1.2'); await v.shot('t1297-pack-off');
    await v.ready(); quiet(); slot.take('1297'); const c = await v.create(); const e = c.id ? await v.setupEnd(id) : { ok: false, message: JSON.stringify(c) };
    check('without the pack', { ok: e.ok, message: e.message }, (x) => x.ok === true && has(x.message, 'your server is ready'), { ok: false, message: 'Update failed' }); await v.settle(); await v.shot('t1297-ready');
    check('of the pack\'s own files, still in the server\'s folder', there(), (x) => same(x, [PACKS[0]]), PACKS.slice(0, 2));
    check('the settings file I changed', fs.existsSync(S + '/' + PACKS[0]) ? fs.readFileSync(S + '/' + PACKS[0], 'utf8') : 'gone', (x) => x === MINE, 'name = "a"\nvalue = "the pack\'s"\n');
    await v.stop(id); slot.free('1297');
    verdict(1297, `own pack "${line}" through the stand-in for Modrinth (made from the app's own Make a modpack…; two config files, a packed Fabric mod whose main class is missing); Quit and started again in between`, '', 't1297.js, t1297-failed.png, t1297-reopened.png, t1297-ready.png');
    await v.remove(id);
  } finally { await v.close().catch(() => {}); }
});
