// 9309 (found with 1309): NeoForge for a newer Minecraft and a damaged mod file: does the Dashboard name it? Not a hand test of its own.
const { test, damage, mods, modsDir, fs, path } = require('./lib.js');
test(9309, async (t) => {
  await t.slot(); const sid = await t.make('Test 9309', 'neoforge', '26.1.2', { mods: ['lithium', 'ferrite-core'] }); await t.autoUpdate(false); let r = await t.start(); t.check('it runs with its mods', r.state === 'running', [r.message, Object.keys(mods(sid))]); await t.stop();
  const jar = Object.keys(mods(sid)).find((x) => /^ferrite/i.test(x)), file = path.join(modsDir(sid), jar), good = fs.readFileSync(file);
  for (const how of ['half', 'bytes']) {
    fs.writeFileSync(file, good); damage(file, how); r = await t.start(); await t.shot(how); const b = await t.problemButtons(), box = String(r.problem || '').split('What Minecraft said')[0], log = t.serverLog().split('\n').filter((x) => /jar file|mod file|ZipException|zip END|Failed to start|failed to load/i.test(x)).slice(0, 8);
    t.fact(`${how}: what Minecraft said`, log); t.fact(`${how}: the start's message`, r.message); t.check(`${how}: the server doesn't start`, r.state === 'stopped', r.state); t.check(`${how}: the Dashboard says FerriteCore stopped the server, its file is damaged`, /FerriteCore stopped the server/.test(box) && /damaged/.test(box), box); t.check(`${how}: with the button Remove FerriteCore`, b.includes('Remove FerriteCore'), b); if (r.state === 'running') await t.stop();
  }
});
