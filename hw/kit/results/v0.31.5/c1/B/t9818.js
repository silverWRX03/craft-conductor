// 9818 (found with 1224): a Modrinth mod set to Players is still counted under Both on the Friends page. Not a hand test of its own.
const { test, mods, flat, sleep } = require('./lib.js');
test(9818, async (t) => {
  await t.slot(); const sid = await t.make('Test 9818', 'fabric', '26.1.2', { mods: ['fabric-api', 'appleskin'], friends: true });
  const count = async (shot) => { const p = await t.friends(); await t.shot(shot, true); return (/\d+ mods: \d+ Both, \d+ Players/i.exec(flat(p)) || [''])[0]; };
  const tag = async () => { await t.manage(); return ((await t.rows()).find((x) => /^appleskin$/i.test(x.name)) || {}).side; };
  const side = async () => ((((await t.get('/api/client')).pack || {}).mods || []).find((x) => /appleskin/i.test(x.name)) || {}).side;
  t.fact('before: the Friends page, the tag in Manage Mods', [await count('1-before'), await tag(), await side()]);
  const s = await t.side('AppleSkin', 'Players'); let c = await count('2-set'), g = await tag(); t.fact('set to Players: the page said, the side in the pack', [s.said, await side()]);
  t.check('set to Players: Manage Mods tags it Players', g === 'Players', g); t.check('set to Players: the Friends page counts it under Players', /\b1 Players/i.test(c), c);
  const u = await t.update(); if (u.state === 'running') await t.stop(); const files = Object.keys(mods(sid)); t.check('after the update it is off the server', files.length > 0 && !files.some((x) => /^appleskin/i.test(x)), files);
  c = await count('3-updated'); g = await tag(); t.fact('after the update: the side in the pack', await side()); t.check('after the update: Manage Mods tags it Players', g === 'Players', g); t.check('after the update: the Friends page counts it under Players', /\b1 Players/i.test(c), c);
});
