// Not a test: which real block mods can't start with a broken settings file (for 1253).
const { test, mods, sdir, fs, path, log, flat } = require('./lib.js');
test(9253, async (t) => {
  await t.slot(); const sid = await t.make('Test 9253', 'fabric', '26.1.2', { mods: ['fabric-api', 'waystones', 'farmers-delight-refabricated', 'storagedrawers', 'adorn', 'comforts', 'supplementaries', 'trash-cans', 'macaws-doors'] }); await t.autoUpdate(false); let r = await t.start(); log('first', r.state, r.message); if (r.state !== 'running') return; await t.stop();
  const dir = sdir(sid, 'server', 'config'), files = []; const walk = (d) => { for (const f of fs.readdirSync(d, { withFileTypes: true })) { const p = path.join(d, f.name); if (f.isDirectory()) walk(p); else files.push(p); } }; walk(dir); log(files.map((x) => path.relative(dir, x)).join(', '));
  const good = Object.fromEntries(files.map((f) => [f, fs.readFileSync(f)]));
  for (const how of ['{ this is [not a settings file = = "', 'half']) for (let i = 0; i < 5; i++) {
    if (!i) for (const f of files) fs.writeFileSync(f, how === 'half' ? good[f].subarray(0, Math.floor(good[f].length / 2)) : how);
    r = await t.start(); log('broken:', how, '->', r.state, flat(r.problem).slice(0, 900)); if (r.state === 'running') { await t.stop(); break; }
    const hit = files.filter((f) => flat(r.problem + r.message).includes(path.basename(f)) || new RegExp(path.basename(f).split(/[-_.]/)[0], 'i').test(r.problem.split('What Minecraft said')[0])); log('named files:', hit.map((x) => path.basename(x)).join(', ')); if (!hit.length) break; for (const f of hit) fs.writeFileSync(f, good[f]);
  }
  for (const f of files) fs.writeFileSync(f, good[f]);
});
