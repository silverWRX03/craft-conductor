// 1278 (#647): on Windows, my own mod file while the server runs with it.
const { test, ownMod, mods, sha1, flat } = require('./lib.js');
test(1278, async (t) => {
  await t.slot(); const sid = await t.make('Test 1278', 'fabric', '26.1.2', { mods: ['fabric-api'], friends: true }), name = 'my-farm-mod.jar', N = /^my-farm-mod\.jar$/;
  const file = await ownMod(name, 'myfarmmod', '1.0.0', {}, 'v1'), newer = await ownMod(name, 'myfarmmod', '1.1.0', {}, 'v2'); await t.local([file]);
  const r = await t.start(); t.check('the server runs with my mod', r.state === 'running' && /myfarmmod/.test(t.serverLog()), r.message);
  const friendsHave = async () => { const c = await t.get('/api/client'); return JSON.stringify([c.local_mods, (c.pack || {}).mods]).includes(name); }, out = [];
  const same = async (what, said) => {
    t.check(`${what}: it says the server is using the file and to stop it first`, /the server is using .*my-farm-mod\.jar: stop the server first/.test(said), said);
    t.check(`${what}: no folder or path in it`, !/[A-Za-z]:\\|\/servers\/|WinError/.test(said)); t.check(`${what}: the file is still there, on, not in friends' download`, mods(sid)[name] === sha1(file) && !mods(sid)[name + '.disabled'] && !(await friendsHave())); out.push(what);
  };
  await same('Switch off', await t.press(N, 'Switch off')); await t.shot('1-switch-off');
  await t.manage(); let from = t.since(); await t.row(N).getByRole('button', { name: 'Remove', exact: true }).click(); await t.answer('Remove'); await new Promise((x) => setTimeout(x, 1500)); await same('Remove', t.said(from));
  await same('Server to Players', (await t.side(N, 'Players')).said); await same('the same name under Local files', await t.local([newer]));
  await t.stop();
  let s = await t.press(N, 'Switch off'); t.check('stopped: Switch off works', !!mods(sid)[name + '.disabled'] && !mods(sid)[name], s); s = await t.press(N, 'Switch on'); t.check('stopped: Switch on works', !!mods(sid)[name], s);
  s = (await t.side(N, 'Players')).said; t.check("stopped: moving it to Players works", !mods(sid)[name] && await friendsHave(), s); s = (await t.side(N, 'Server')).said; t.check('stopped: moving it back works', !!mods(sid)[name] && !(await friendsHave()), s);
  await t.manage(); from = t.since(); await t.row(N).getByRole('button', { name: 'Remove', exact: true }).click(); await t.answer('Remove'); await new Promise((x) => setTimeout(x, 1500)); t.check('stopped: Remove works', !mods(sid)[name], t.said(from));
});
