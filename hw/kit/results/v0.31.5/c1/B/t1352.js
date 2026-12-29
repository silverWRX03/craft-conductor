// 1352 (#716): Zoomify from CurseForge on NeoForge. Needs the published build (its CurseForge key).
const { test, mods } = require('./lib.js');
test(1352, async (t) => {
  await t.needsCurseForge(); await t.slot(); const sid = await t.make('Test 1352', 'neoforge', process.env.MC1352 || '26.1.2', { mods: [] }); const a = await t.download(['Zoomify'], { source: 'curseforge' }), names = async () => { await t.manage(); return (await t.rows()).map((x) => `${x.name} [${x.side}]${/may not|won't|problem|needs/i.test(x.text) ? ' ' + x.text : ''}`); }; let l = await names(); t.check("it's added", /Added 1/.test(a.said) && l.some((x) => /^Zoomify/.test(x)), [a.said, l]);
  const p = await t.look(); t.check('the update check finds no problem with it', !/Zoomify[^\n]*(won't|can't|needs|problem|not found|left out)/i.test(p), p.slice(0, 700)); const u = await t.update(); if ((await t.status()).state !== 'running') await t.start(); t.check('after the update the server starts', (await t.status()).state === 'running', u.message); l = await names(); const row = l.find((x) => /^Zoomify/.test(x)) || ''; t.fact('its row on the Mods page', row);
  // (Modrinth, in the rehearsal, says that it is for players only: it's then in their download, not in the server's folder)
  t.check('with it', Object.keys(mods(sid)).some((x) => /zoomify/i.test(x)) || (!!process.env.DRY && /\[Players\]/.test(row)), [Object.keys(mods(sid)), row]); await t.stop(); l = await names(); t.check("the Fabric library isn't on the Mods page", !l.some((x) => /fabric/i.test(x)), l);
});
