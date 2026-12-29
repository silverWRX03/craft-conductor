// 1313: the pack of 1297 with a world of mine; my settings file and data pack put in by hand; again (fails), then without the pack and with another world.
const { run, slot, quiet, log, fs, check, verdict, A, OUT, has, same, tree, unzip } = require('./lib.js'); const seeds = require('./worlds/seeds.json');
const P = require('./lib.js').ports(1);
run('1313', async (u) => {
  const { page } = u, T = OUT + '/t1313-tmp'; fs.rmSync(T, { recursive: true, force: true }); unzip(A + '/worlds/myworld.zip', T); const first = tree(T + '/world');
  await u.newServer(); await u.type('Fabric'); const line = await u.pack('cc-test files', 'CC-Test Files Pack', '1.0.0');
  await u.fill({ name: 'Test 1313', port: P[0] }); await u.worldZip(A + '/worlds/myworld.zip');
  await u.ready(); quiet(); slot.take('1313'); const { id, ...r } = await u.make(); slot.free('1313'); await u.settle(); await u.shot('t1313-failed1');
  check('the first try', { ok: r.ok, message: r.message.split('\n')[0] }, (x) => x.ok === false, { ok: true, message: '' });
  const S = u.server(id), mine = 'name = "a"\nvalue = "changed by me"\n', cfg = S + '/config/cc-a.toml', ls = () => fs.readdirSync(S + '/config').filter((x) => /^cc-/.test(x)).sort();
  const theirs = fs.readFileSync(cfg, 'utf8'); fs.writeFileSync(cfg, mine); fs.mkdirSync(S + '/world/datapacks', { recursive: true }); fs.copyFileSync(A + '/packs/mine.zip', S + '/world/datapacks/put-by-hand.zip');
  await u.ready(); quiet(); slot.take('1313'); const c2 = await u.create(); const r2 = c2.id ? await u.setupEnd(id) : { ok: null, message: JSON.stringify(c2) }; slot.free('1313'); await u.settle(); await u.shot('t1313-failed2');
  check('the second try', { ok: r2.ok, message: r2.message.split('\n')[0] }, (x) => x.ok === false, { ok: true, message: '' });
  check('config after it, and what the two files say', { files: ls(), its: fs.readFileSync(cfg, 'utf8'), old: fs.existsSync(cfg + '.old') ? fs.readFileSync(cfg + '.old', 'utf8') : '' }, (x) => x.its === theirs && x.old === mine, { files: [], its: mine, old: '' });
  check('Activity\'s lines with "kept as"', (await u.events(id)).filter((x) => has(x, 'kept as')), (x) => x.some((l) => has(l, 'cc-a.toml.old')), ['kept as world-old']);
  await u.noPack(); await u.version('26.1.2');
  await page.getByRole('button', { name: 'Choose another', exact: true }).click(); await page.locator('#pick-world input[type=file]').setInputFiles(A + '/worlds/otherworld.zip'); await page.locator('#pick-world').waitFor({ state: 'detached', timeout: 120000 }); await u.settle(800);
  check('the world under World now', await u.world(), (x) => has(x, 'otherworld'), 'myworld');
  await u.ready(); quiet(); slot.take('1313'); const c3 = await u.create(); const r3 = c3.id ? await u.setupEnd(id) : { ok: null, message: JSON.stringify(c3) }; await u.settle(); const said = await u.said(); await u.shot('t1313-ready');
  check('the third try', { ok: r3.ok, message: r3.message }, (x) => x.ok === true && has(x.message, 'your server is ready', "world in the server's folder already", 'kept as world-old'), { ok: true, message: 'your server is ready (Minecraft 26.1.2); press Start to play' });
  check('the page\'s own words (toasts, bell)', [...said.toasts, ...said.bell].filter((x) => has(x, 'world')), (x) => x.some((l) => has(l, 'world-old')), ['Your server is ready']);
  check('config now, and what my file says', { files: ls(), its: fs.existsSync(cfg) ? fs.readFileSync(cfg, 'utf8') : '' }, (x) => x.its === mine && same(x.files, ['cc-a.toml']), { files: ['cc-a.toml', 'cc-a.toml.old'], its: theirs });
  const old = tree(S + '/world-old'), hand = old['datapacks/put-by-hand.zip'], differs = Object.keys(first).filter((f) => old[f] !== first[f]);
  check('world-old beside the first world\'s zip', { files: Object.keys(old).length, of: Object.keys(first).length, differs, 'my data pack': !!hand }, (x) => x.of > 0 && !x.differs.length && x['my data pack'], { files: 9, of: 9, differs: ['level.dat'], 'my data pack': true });
  await u.running(id); check('/seed (mine 1st, 2nd: ' + seeds.myworld + ', ' + seeds.otherworld + ')', await u.seed(id), (x) => x === seeds.otherworld, seeds.myworld);
  await u.stop(id); slot.free('1313'); fs.rmSync(T, { recursive: true, force: true });
  verdict(1313, `own pack "${line}" through the stand-in for Modrinth; two worlds of my own as .zip, told apart by /seed and checksums`, '', 't1313.js, t1313-*.png'); await u.remove(id);
});
