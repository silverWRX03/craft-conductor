// 1289 (#661): a broken library and another broken mod; Remove on the library twice, asking about the mod that needs it by name.
const { test, madeMod, mods, modsDir, fs, path } = require('./lib.js');
test(1289, async (t) => {
  await t.slot(); const sid = await t.make('Test 1289', 'fabric', '26.1.2', { mods: ['fabric-api', 'double-doors', 'ferrite-core'] }); let r = await t.start(); t.check('it runs with Double Doors, its library Collective and FerriteCore', r.state === 'running' && ['collective', 'doubledoors', 'ferritecore'].every((x) => Object.keys(mods(sid)).some((y) => y.toLowerCase().startsWith(x))), Object.keys(mods(sid))); await t.stop();
  const f = (re) => Object.keys(mods(sid)).find((x) => re.test(x)), lib = f(/^collective/i), other = f(/^ferrite/i), needs = f(/^doubledoors/i);
  for (const [jar, id] of [[lib, 'collective'], [other, 'ferritecore']]) { const p = path.join(modsDir(sid), jar); fs.copyFileSync(await madeMod(jar, { id, do: 'throw', say: id + ' is broken on purpose', base: p }, 'broken'), p); }
  const asks = []; let named = 0;
  for (let i = 0; i < 6; i++) {
    r = await t.start(); await t.shot('start-' + (i + 1)); if (r.state === 'running') break; const b = await t.problemButtons(), box = r.problem.split('What Minecraft said')[0];
    if (/collective/i.test(b.join())) { named++; const q = await t.ask(/^Remove Collective/, 'Remove'); asks.push([q.asked, q.said]); t.check(`time ${named} that Collective is named: Remove asks about Double Doors by name, and it isn't said that it's not in the mod list`, /Double Doors/.test(q.asked) && !/isn't in the mod list|not in the mod list/.test(q.asked + q.said), [q.asked, q.said]); }
    else { t.fact(`start ${i + 1} named`, box); const q = await t.ask(/^Remove/, 'Remove'); asks.push([q.asked, q.said]); }
  }
  t.check('Collective was named on the Dashboard', named > 0, named); t.check('the server runs in the end', r.state === 'running', [r.message, asks]); const now = Object.keys(mods(sid)); t.check("no active file of Collective or Double Doors is left in the mods folder", ![lib, needs].some((x) => now.includes(x)), now);
  t.fact("times that the Dashboard named the library (the second time is the test's \"if\")", named);
});
