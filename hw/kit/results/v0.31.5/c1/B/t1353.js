// 1353 (#728): a CurseForge mod whose library has no file for the newest Minecraft. Needs the published build (its CurseForge key). The mod whose library has no file is named here (others: CF_LACKS, CF_LIB): no searching with every user's key.
const { test } = require('./lib.js');
test(1353, async (t) => {
  await t.needsCurseForge(); const fits = process.env.CF_FITS || 'Lithium';
  await t.slot(); await t.make('Test 1353', 'fabric', process.env.MC1353 || '26.4.1', { mods: [] }); await t.unslot(); const { name: lacks, lib } = { name: process.env.CF_LACKS || 'Serene Seasons Color Addon', lib: process.env.CF_LIB || 'Serene Seasons' }; t.fact('the mod, and its library without a file for this Minecraft', [lacks, lib]); const names = async () => (await t.get('/api/mods')).configured.map((x) => x.name); const a = await t.download([lacks], { source: 'curseforge' }); await t.shot('1'); let l = await names(); t.check("the first isn't added", !l.some((x) => x.startsWith(lacks)), [a.said, l]); t.check('and the message names the library', a.said.includes(lib), a.said);
  const b = await t.download([fits], { source: 'curseforge' }); l = await names(); t.check('another one that fits is added', l.some((x) => x.startsWith(fits)), [b.said, l]); const p = await t.look(); t.check('the update check has nothing to say about the first one', !p.includes(lacks), p.slice(0, 700));
});
