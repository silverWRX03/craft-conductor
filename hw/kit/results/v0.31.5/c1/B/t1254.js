// 1254 (#622): Remove on Balm, which two other mods need; and on a broken mod that nothing needs.
const { test, madeMod, mods, modsDir, fs, path } = require('./lib.js');
test(1254, async (t) => {
  await t.slot(); const sid = await t.make('Test 1254', 'fabric', '26.1.2', { mods: ['fabric-api', 'waystones', 'crafting-tweaks', 'lithium', 'ferrite-core'] });
  const f = (re) => Object.keys(mods(sid)).find((x) => re.test(x)), balm = f(/^balm/i), p = path.join(modsDir(sid), balm); t.check('Waystones, Crafting Tweaks and Balm are there', !!balm && !!f(/^waystones/i) && !!f(/^craftingtweaks/i), Object.keys(mods(sid)));
  fs.copyFileSync(await madeMod(balm, { id: 'balm', do: 'throw', say: 'Balm is broken on purpose', base: p }, 'broken'), p);
  let r = await t.start(); await t.shot('1-balm'); let b = await t.problemButtons(); t.check('Start fails, with the button Remove Balm', r.state === 'stopped' && b.includes('Remove Balm'), [r.problem, b]);
  let q = await t.ask(/^Remove Balm/, 'Cancel'); t.check('it asks: Balm is needed by Waystones and Crafting Tweaks, which would be removed too', /Balm is needed by/.test(q.asked) && /Waystones/.test(q.asked) && /Crafting Tweaks/.test(q.asked) && /remov(es|ed).* too/.test(q.asked), q.asked);
  const three = ['Balm', 'Waystones', 'Crafting Tweaks'], rows = async () => { await t.manage(); return (await t.rows()).map((x) => x.name + ' [' + x.tags + ']'); }; let m = await rows(); t.check('Cancel: all three are still in Manage Mods', three.every((x) => m.some((y) => y.startsWith(x + ' ['))), m);
  await t.go('dashboard'); q = await t.ask(/^Remove Balm/, 'Remove'); t.fact('Manage Mods right after Remove', await t.listed()); r = await t.start(); t.check('Remove, then Start: it works', r.state === 'running', [q.asked, q.said, r.message]); await t.stop(); m = await rows(); t.check('all three are gone from Manage Mods', m.length > 0 && m.every((x) => !/^(Balm|Waystones|Crafting Tweaks) \[/.test(x)), m);
  const now = Object.keys(mods(sid)); t.check('no active file of the three is left', !now.some((x) => /^(balm|waystones|craftingtweaks).*\.jar$/i.test(x)), now);
  const fc = f(/^ferrite/i), p2 = path.join(modsDir(sid), fc); fs.copyFileSync(await madeMod(fc, { id: 'ferritecore', do: 'throw', say: 'broken on purpose', base: p2 }, 'broken'), p2); r = await t.start(); q = await t.ask(/^Remove FerriteCore/, 'Remove');
  t.check('a broken mod that nothing needs: Remove takes it away at once, without a question', q.asked === '' && /Removed/.test(q.said), [q.asked, q.said]); r = await t.start(); t.check('and Start works', r.state === 'running', r.message);
});
