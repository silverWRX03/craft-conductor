// 1464: an own pack for Minecraft 1.17 that asks for Fabric 0.11.3: the setup stops and says that it's too old. Its 1.1 asks for 0.12.0: the server is made.
const { run, slot, quiet, check, verdict, has, short } = require('./lib.js'); const used = [];
const P = require('./lib.js').ports(2);
run('1464', async (u) => {
  const ids = [], make = async (version, name, port, shot) => { await u.newServer(); await u.type('Fabric'); used.push(await u.pack('cc-test old fabric', 'CC-Test Old Fabric Pack', version)); await u.fill({ name, port }); await u.ready(); quiet(); slot.take('1464'); const { id, ...r } = await u.make(); ids.push(id); await u.settle(); await u.shot(shot); return { id, r }; };
  const a = await make('1.0', 'Test 1464', P[0], 't1464-0.11.3'); if (a.r.ok) await u.stop(a.id); slot.free('1464'); const box = a.r.ok ? 'no box: the server was made' : await u.failBox();
  const want = 'Fabric 0.11.3 is too old to be set up here (the oldest that works is 0.12): choose another version of the modpack, or change loader_version in craft-conductor.toml';
  check('Fabric 0.11.3: setup, and what the page says', { ok: a.r.ok, page: short(box, 400) }, (x) => x.ok === false && has(x.page, want), { ok: false, page: "Fabric 0.11.3 isn't available any more: choose another version of the modpack, or change loader_version in craft-conductor.toml" });
  const b = await make('1.1', 'Test 1464 b', P[1], 't1464-0.12.0'), s = await u.status(b.id), lk = (await u.api('/api/status', undefined, b.id).catch(() => null)) || s; if (s.state !== 'stopped') await u.stop(b.id); slot.free('1464');
  check('Fabric 0.12.0: setup', { ok: b.r.ok, message: short(b.r.message, 300), minecraft: lk.minecraft, loader: lk.loader, 'its version': lk.loader_version }, (x) => x.ok === true && has(x.message, 'your server is ready') && x.minecraft === '1.17' && x['its version'] === '0.12.0', { ok: true, message: 'your server is ready', minecraft: '1.17', loader: 'fabric', 'its version': '0.20.1' });
  verdict(1464, `own pack ${used.map((x) => `"${x}"`).join(' and ')} (no mods) through the stand-in for Modrinth; Fabric's own site is the real one`, '', 't1464.js, t1464-*.png'); for (const id of ids) await u.remove(id);
});
