// 1286 (#657): Fabric API taken off the list, but a mod of my own needs it; with Auto-update on, then off.
const { test, dl, ownBuild, mods, flat, log } = require('./lib.js');
test(1286, async (t) => {
  const mc = '26.1.2', src = await dl('appleskin', { mc }), third = await ownBuild(src.path, 'appleskin-my-own-build.jar'), out = [];
  await t.slot();
  const SAYS = /Fabric API is still installed, though it's off the mod list/;
  for (const auto of [true, false]) {
    const tag = auto ? 'Auto-update on' : 'Auto-update off', has = (re) => Object.keys(mods(t.sid)).find((x) => re.test(x));
    await t.make('Test 1286' + (auto ? '' : ' off'), 'fabric', mc, { mods: [] }, auto ? 0 : 1); await t.autoUpdate(auto);
    await t.download(['Fabric API', 'Lithium']); const loc = await t.local([third]);
    t.check(`${tag}: the third mod went in as my own file`, /added as your own file/.test(loc), loc);
    let r = await t.start();
    if (!auto && !has(/^fabric-api/i)) { log(tag, '(getting ready) the added mods go in with Update'); if ((await t.status()).state === 'running') await t.stop(); const u0 = await t.update(); r = u0.state === 'running' ? u0 : await t.start(); }
    t.check(`${tag}: the server runs with all three`, r.state === 'running' && !!has(/^fabric-api/i) && !!has(/^lithium/i) && !!has(/my-own/), Object.keys(mods(t.sid)));
    await t.stop(); const api = has(/^fabric-api/i), was = mods(t.sid)[api], rm = await t.remove('Fabric API'); await t.shot(`${auto ? 'on' : 'off'}-removed`);
    r = await t.start(); await t.shot(`${auto ? 'on' : 'off'}-started`);
    t.check(`${tag}: after Remove and Start the server runs`, r.state === 'running', [flat(rm.asked), r.message]);
    t.check(`${tag}: Fabric API's file is still there, unchanged`, mods(t.sid)[api] === was, Object.keys(mods(t.sid)));
    t.check(`${tag}: the message says it's still installed though it's off the mod list`, SAYS.test(r.message) && SAYS.test(r.said.replace(/\s+/g, ' ')), r.said || r.message);
    await t.download(['FerriteCore']); let msg;
    if (auto) {
      await t.go('dashboard'); const from = t.since(); await t.page.locator('#btn-restart').click(); await t.maybe('Yes', 2); const s = await t.idle(900); await new Promise((x) => setTimeout(x, 2500));
      msg = s.last_job.message; t.check(`${tag}: restarted with another mod: it runs, the mod is in the folder`, s.state === 'running' && !!has(/^ferritecore/i), [msg, Object.keys(mods(t.sid))]); msg += '\n' + t.said(from);
    } else {
      const u = await t.update(); msg = u.message + '\n' + u.said; t.check(`${tag}: Update puts the mod in, and the server runs`, u.applied && u.ok && u.state === 'running' && !!has(/^ferritecore/i), [u.message, Object.keys(mods(t.sid))]);
    }
    t.check(`${tag}: it says so of Fabric API again`, SAYS.test(msg), msg); t.check(`${tag}: Fabric API's file is still there`, mods(t.sid)[api] === was);
    const from = t.since(), page = await t.look(); await t.shot(`${auto ? 'on' : 'off'}-uptodate`);
    t.check(`${tag}: with nothing new it only says that it's up to date`, /Up to date/.test(page) && !/still installed|Ready:/.test(page + t.said(from)), [page.slice(0, 260), t.said(from)]);
    await t.stop(); out.push(`${tag}: "${flat(r.message)}"`);
  }
});
