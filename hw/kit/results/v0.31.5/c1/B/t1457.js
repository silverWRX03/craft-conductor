// 1457 (#821): a mod set to Players is counted under Players on the Friends page: at once, after the update, after a restart of Craft Conductor; and under Both again when it's set back.
const { test, mods, flat, sleep } = require('./lib.js');
test(1457, async (t) => {
  await t.slot(); const sid = await t.make('Test 1457', 'fabric', '26.1.2', { mods: ['fabric-api'], friends: true }), V = /^Simple Voice Chat$/, off = async () => { if ((await t.status()).state === 'running') await t.stop(); }, files = () => Object.keys(mods(sid)), there = () => files().some((x) => /^voicechat.*\.jar$/.test(x));
  // what the Friends page counts, and the tag in Manage Mods beside it
  const look = async (when, both, players, tag, shot) => {
    const c = (/\d+ mods: \d+ Both, \d+ Players/i.exec(flat(await t.friends())) || [''])[0]; await t.shot(shot, true); const n = (/(\d+) Both, (\d+) Players/i.exec(c) || []).slice(1).map(Number); await t.manage(); const g = ((await t.rows()).find((x) => V.test(x.name)) || {}).side;
    t.check(`${when}: the Friends page counts ${both} Both, ${players} Players`, n[0] === both && n[1] === players, c); t.check(`${when}: Manage Mods tags it ${tag}`, g === tag, g);
  };
  const a = await t.download(['Simple Voice Chat'], { early: true }); let u = await t.update(); await off(); t.check('added with Download mods and updated: it is on the server', u.ok && there(), [a.said, u.message, files()]); await look('added', 2, 0, 'Both', '1-added');
  const s = await t.side('Simple Voice Chat', 'Players'); t.fact('set to Players, the page said', s.said); await look('at once', 1, 1, 'Players', '2-players');
  u = await t.update(); await off(); t.check('after the update it is off the server', u.ok && files().length > 0 && !there(), [u.message, files()]); await look('after the update', 1, 1, 'Players', '3-updated');
  await t.kit('down'); await t.panelBack(); await look('after a restart of Craft Conductor', 1, 1, 'Players', '4-restarted');
  const f = await t.friend('1'); t.check('friends get it', f.code === 0 && Object.keys(f.mods).some((x) => /^voicechat.*\.jar$/.test(x)), [f.code, Object.keys(f.mods)]);
  const b = await t.side('Simple Voice Chat', 'Both'); t.fact('set back to Both, the page said', b.said); await look('set back', 2, 0, 'Both', '5-back');
  u = await t.update(); await off(); t.check('and after the next update it is on the server again', u.ok && there(), [u.message, files()]); await look('set back and updated', 2, 0, 'Both', '6-back-updated');
});
