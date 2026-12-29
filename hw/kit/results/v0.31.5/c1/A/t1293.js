// 1293: a pack that brings a world, and a mod that stops Minecraft; both taken off, New world with a seed. Then a pack with only data packs and my own world, which has one of the same name.
const { run, slot, quiet, log, fs, check, verdict, A, tree, has, same } = require('./lib.js'); const seeds = require('./worlds/seeds.json'), STOP = A + '/packs/cc-stopper-1.0.0.jar';
const READY = [(x) => x.ok === true && has(x.message, 'your server is ready'), { ok: false, message: 'Update failed' }];
const P = require('./lib.js').ports(2);
run('1293', async (u) => {
  await u.newServer(); await u.type('Fabric'); const l1 = await u.pack('cc-test world', 'CC-Test World Pack', '1.0.0'); await u.localMod(STOP); await u.fill({ name: 'Test 1293', port: P[0] });
  await u.ready(); quiet(); slot.take('1293'); const { id, ...r } = await u.make(); slot.free('1293'); await u.settle(); await u.shot('t1293-failed'); const S = u.server(id), packs = tree(S + '/world');
  check('one: setup, with the pack\'s world in the folder', { ok: r.ok, message: r.message.split('\n')[0], 'world files': Object.keys(packs).length }, (x) => x.ok === false && x['world files'] > 0, { ok: false, message: '', 'world files': 0 });
  await u.noPack(); await u.unmod('cc-stopper'); await u.version('26.1.2'); await u.newWorld(); await u.fill({ seed: '424242' }); await u.shot('t1293-again'); check('one: the world chosen', await u.world(), (x) => has(x, 'new world'), 'packworld');
  await u.ready(); quiet(); slot.take('1293'); const c = await u.create(), e = c.id ? await u.setupEnd(id) : { ok: null, message: JSON.stringify(c) }; check('one: again without both', { ok: e.ok, message: e.message }, ...READY);
  await u.running(id); check('one: /seed (typed: 424242; the pack\'s: ' + seeds.packworld + ')', await u.seed(id), (x) => x === '424242', seeds.packworld);
  await u.say(id, 'forceload add 0 0', /marked|already/i); check('one: the pack\'s world\'s diamond block at 0 200 0', (await u.say(id, 'execute if block 0 200 0 minecraft:diamond_block', /Test (passed|failed)|not loaded/)).join(' ').replace(/.*INFO\]: /, ''), (x) => has(x, 'test failed'), 'Test passed');
  await u.say(id, 'save-all flush', /Saved/); await u.stop(id); slot.free('1293'); const now = tree(S + '/world');
  check('one: files of the pack\'s world that are left, and world folders', { now: Object.keys(now).length, left: Object.keys(packs).filter((f) => now[f] === packs[f] && fs.statSync(S + '/world/' + f).size > 0), folders: fs.readdirSync(S).filter((x) => /world/.test(x)) }, (x) => x.now > 0 && !x.left.length && same(x.folders, ['world']), { now: 9, left: ['level.dat'], folders: ['world'] }); await u.remove(id);
  // ---- only data packs, and a world of mine with one of the same name
  await u.newServer(); await u.type('Fabric'); const l2 = await u.pack('cc-test data', 'CC-Test Data Pack', '1.0.0'); await u.localMod(STOP); await u.worldZip(A + '/worlds/myworld-dp.zip'); await u.fill({ name: 'Test 1293 b', port: P[1] });
  await u.ready(); quiet(); slot.take('1293'); const { id: id2, ...r2 } = await u.make(); slot.free('1293'); await u.settle(); const S2 = u.server(id2), dp = () => fs.existsSync(S2 + '/world/datapacks') ? fs.readdirSync(S2 + '/world/datapacks').sort() : [];
  check('two: setup, and my world\'s data packs then', { ok: r2.ok, message: r2.message.split('\n')[0], datapacks: dp() }, (x) => x.ok === false && x.datapacks.includes('packs-other.zip'), { ok: false, message: '', datapacks: ['mine.zip'] });
  await u.noPack(); await u.unmod('cc-stopper'); await u.version('26.1.2'); check('two: the world chosen', await u.world(), (x) => has(x, 'myworld'), 'New world');
  await u.ready(); quiet(); slot.take('1293'); const c2 = await u.create(), e2 = c2.id ? await u.setupEnd(id2) : { ok: null, message: JSON.stringify(c2) }; check('two: again without both', { ok: e2.ok, message: e2.message }, ...READY); await u.shot('t1293-ready2');
  await u.running(id2); check('two: /seed (my world\'s: ' + seeds.myworld + ')', await u.seed(id2), (x) => x === seeds.myworld, seeds.packworld);
  check('two: what the data pack mine.zip says (/function cctest:who)', (await u.say(id2, 'function cctest:who', /data pack:|Unknown|Can't/i)).join(' ').replace(/.*INFO\]: /, ''), (x) => has(x, 'data pack: your own'), "data pack: the pack's mine"); check('two: my world\'s data packs now', dp(), (x) => x.includes('mine.zip') && !x.includes('packs-other.zip'), ['mine.zip', 'packs-other.zip']);
  await u.stop(id2); slot.free('1293'); verdict(1293, `own packs "${l1}" (with a world) and "${l2}" (only data packs) through the stand-in for Modrinth; a Fabric mod of my own whose main class is missing, to stop Minecraft`, '', 't1293.js, t1293-*.png'); await u.remove(id2);
});
