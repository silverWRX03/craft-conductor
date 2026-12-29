// 1301 (#675): a removed mod, and the port taken by another program; with Auto-update off and on.
const { test, holdPort, mods } = require('./lib.js');
test(1301, async (t) => {
  await t.slot();
  for (const auto of [false, true]) {
    const tag = auto ? 'Auto-update on' : 'Auto-update off', sid = await t.make('Test 1301' + (auto ? ' on' : ''), 'fabric', '26.1.2', { mods: ['lithium', 'ferrite-core'] }); await t.autoUpdate(auto); let r = await t.start(); t.check(`${tag}: it runs once`, r.state === 'running', r.message); await t.stop();
    const jar = Object.keys(mods(sid)).find((x) => /^ferrite/i.test(x)); await t.remove('FerriteCore'); const names = async () => (await t.backups()).map((x) => x.name), b0 = await names(); const held = await holdPort(t.port);
    try {
      for (const n of [1, 2]) { r = await t.start(); await t.shot(`${auto ? 'on' : 'off'}-${n}`); t.check(`${tag}, port taken, Start ${n}: it fails and says that another program is using the port`, r.state === 'stopped' && /another program is using/i.test(r.problem + r.message) && /port/i.test(r.problem + r.message), [r.message, r.problem]); }
      const b1 = await names(); t.check(`${tag}: no backup more on the Backups page after the two tries`, JSON.stringify(b1) === JSON.stringify(b0), [b0, b1]);
    } finally { await held.close(); }
    r = await t.start(); t.check(`${tag}: the port free again: the server runs`, r.state === 'running', r.message); t.check(`${tag}: the removed mod's file is gone`, !!jar && !Object.keys(mods(sid)).some((x) => x.startsWith(jar)), [jar, Object.keys(mods(sid))]); await t.stop();
  }
});
