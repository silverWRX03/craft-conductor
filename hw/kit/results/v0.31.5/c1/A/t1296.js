// 1296: a world copied into the server's folder by hand after a failed setup, then a pack that brings one; and one put in place of the pack's.
const { run, slot, quiet, log, fs, check, verdict, A, tree, unzip, OUT, has } = require('./lib.js'); const seeds = require('./worlds/seeds.json'), STOP = A + '/packs/cc-stopper-1.0.0.jar';
const KEPT = [(x) => x.ok === true && has(x.message, 'your server is ready', "world in the server's folder already", 'kept as world-old'), { ok: true, message: 'your server is ready (Minecraft 26.1.2); press Start to play' }];
const P = require('./lib.js').ports(2);
run('1296', async (u) => {
  const T = OUT + '/t1296-tmp'; fs.rmSync(T, { recursive: true, force: true }); unzip(A + '/worlds/otherworld.zip', T); const mine = tree(T + '/world');
  const whole = (S) => { const o = tree(S + '/world-old'); return { files: Object.keys(o).length, of: Object.keys(mine).length, differs: Object.keys(mine).filter((f) => o[f] !== mine[f]) }; }, WHOLE = [(x) => x.of > 0 && !x.differs.length, { files: 8, of: 9, differs: ['level.dat'] }];
  // ---- no pack at first
  await u.newServer(); await u.type('Fabric'); await u.version('26.1.2'); await u.localMod(STOP); await u.fill({ name: 'Test 1296', port: P[0] });
  await u.ready(); quiet(); slot.take('1296'); const { id, ...r } = await u.make(); slot.free('1296'); await u.settle(); const S = u.server(id); check('one: setup without a pack, and a world there already', { ok: r.ok, message: r.message.split('\n')[0], world: fs.existsSync(S + '/world/level.dat') }, (x) => x.ok === false && !x.world, { ok: true, message: '', world: false });
  fs.cpSync(T + '/world', S + '/world', { recursive: true }); await u.unmod('cc-stopper'); const line = await u.pack('cc-test world', 'CC-Test World Pack', '1.0.0'); await u.shot('t1296-pack');
  await u.ready(); quiet(); slot.take('1296'); const c = await u.create(), e = c.id ? await u.setupEnd(id) : { ok: null, message: JSON.stringify(c) }; await u.settle(); const said = await u.said(); await u.shot('t1296-ready');
  check('one: with the pack', { ok: e.ok, message: e.message }, ...KEPT); check('one: the page\'s own words (toasts, bell)', [...said.toasts, ...said.bell].filter((x) => has(x, 'world')), (x) => x.some((l) => has(l, 'world-old')), ['Your server is ready']);
  await u.running(id); check('one: /seed (the pack\'s: ' + seeds.packworld + ', mine: ' + seeds.otherworld + ')', await u.seed(id), (x) => x === seeds.packworld, seeds.otherworld); await u.stop(id); slot.free('1296'); check('one: world-old beside the world I copied', whole(S), ...WHOLE); await u.remove(id);
  // ---- the pack's world replaced by hand, another one picked on the page
  await u.newServer(); await u.type('Fabric'); await u.pack('cc-test world', 'CC-Test World Pack', '1.0.0'); await u.localMod(STOP); await u.fill({ name: 'Test 1296 b', port: P[1] });
  await u.ready(); quiet(); slot.take('1296'); const { id: id2, ...r2 } = await u.make(); slot.free('1296'); await u.settle(); const S2 = u.server(id2); check('two: setup with the pack, and its world there', { ok: r2.ok, message: r2.message.split('\n')[0], world: fs.existsSync(S2 + '/world/level.dat') }, (x) => x.ok === false && x.world, { ok: false, message: '', world: false });
  fs.rmSync(S2 + '/world', { recursive: true }); fs.cpSync(T + '/world', S2 + '/world', { recursive: true }); await u.unmod('cc-stopper'); await u.worldZip(A + '/worlds/myworld.zip'); check('two: the world picked', await u.world(), (x) => has(x, 'myworld'), 'New world');
  await u.ready(); quiet(); slot.take('1296'); const c2 = await u.create(), e2 = c2.id ? await u.setupEnd(id2) : { ok: null, message: JSON.stringify(c2) }; await u.settle(); await u.shot('t1296-ready2'); check('two: again', { ok: e2.ok, message: e2.message }, ...KEPT);
  await u.running(id2); check('two: /seed (the one picked: ' + seeds.myworld + ')', await u.seed(id2), (x) => x === seeds.myworld, seeds.otherworld); await u.stop(id2); slot.free('1296'); check('two: world-old beside the world I put there', whole(S2), ...WHOLE);
  verdict(1296, `own pack "${line}" with a world through the stand-in for Modrinth; worlds of my own told apart by /seed and checksums; a mod of my own whose main class is missing`, '', 't1296.js, t1296-*.png'); await u.remove(id2); fs.rmSync(T, { recursive: true, force: true });
});
