// 1229 (#591): one copy of each mod for friends when one comes from CurseForge. Needs the real build (its CurseForge key).
const { test, mods, flat, sleep, log } = require('./lib.js');
test(1229, async (t) => {
  await t.needsCurseForge();
  await t.slot(); const sid = await t.make('Test 1229', 'fabric', '26.1.2', { mods: ['fabric-api'], friends: true }), like = (o, re) => Object.entries(o).filter(([f]) => re.test(f));
  const CF = process.env.CF_CLOTH || 'Cloth Config API'; await t.download([CF], { source: 'curseforge' }); await t.download(['Roughly Enough Items (REI)']); const u = await t.update(); if (u.state === 'running') await t.stop();
  const s = like(mods(sid), /cloth-?config/i); t.check("the server's mods folder has the library once", u.ok && s.length === 1, [u.message, Object.keys(mods(sid))]); await t.shot('1-server');
  let f = await t.friend('1'), c = like(f.mods, /cloth-?config/i); t.check("a friend's new setup has it once too, the same file as the server's", f.code === 0 && c.length === 1 && s.length === 1 && c[0][1] === s[0][1], [s, c]);
  await t.download(['Iris Shaders'], { source: 'curseforge' }); await t.side(/^Iris/, 'Players').catch((e) => log('already Players?', e.message.split('\n')[0])); await t.shot('2-iris');
  // (some days the newest Iris and the newest Sodium don't work together: Manage Mods says so then and offers a version that does. Pressed, as a person would)
  await t.manage(); await sleep(6000); const use = t.page.locator('.mod-manager-row').getByRole('button', { name: /^Use .*(sodium|iris)/i }).first(); if (await use.count()) { const from = t.since(), what = flat(await use.innerText()); await use.click(); await sleep(6000); t.fact('Manage Mods offered a version, pressed', [what, t.said(from)]); }
  f = await t.friend('2'); const i = like(f.mods, /^iris/i), so = like(f.mods, /^sodium/i); t.check('one Iris and one Sodium', f.code === 0 && i.length === 1 && so.length === 1, Object.keys(f.mods));
  t.not('a new Prism instance, Minecraft starting and joining, and the shader ticked on the friend\'s page: they need Prism and the game (main agent or tester E)');
});
