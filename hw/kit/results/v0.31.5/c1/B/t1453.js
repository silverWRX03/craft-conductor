// 1453 (#817): a mod that isn't installed yet, set to Server and then to Both: its row says so at once, and friends have it again.
const { test, mods } = require('./lib.js');
test(1453, async (t) => {
  await t.slot(); const sid = await t.make('Test 1453', 'fabric', '26.1.2', { mods: ['fabric-api', 'lithium'], friends: true }), name = 'AppleSkin', re = /^appleskin.*\.jar$/i, here = () => Object.keys(mods(sid)).filter((x) => re.test(x));
  const look = async () => { await t.manage(); return (await t.rows()).find((x) => x.name === name) || { side: '', text: 'no such row' }; }, WAITS = /Added; installed with the next update\./i;
  const off = (await t.status()).state, d = await t.download([name]), first = await look(); await t.shot('1-added'); t.check("the server is off, the mod is added and not installed: its row says 'Added; installed with the next update.', and Both", off === 'stopped' && !here().length && WAITS.test(first.text) && first.side === 'Both', [off, d.said, here(), first.text]);
  for (const to of ['Server', 'Both']) {
    const s = await t.side(name, to), at = (await t.rows()).find((x) => x.name === name) || { side: '', text: 'no such row' }; await t.shot('2-' + to); t.check(`set to ${to}: its row says ${to} at once`, s.now === to && at.side === to, [s.said, at.text]);
    if (to === 'Server') { const f = await t.friend('server'); t.fact("a friend's mods while it says Server", Object.keys(f.mods)); await t.go('mods'); }
  }
  await t.reload(); const again = await look(); await t.shot('3-loaded-again'); t.check('Both also after loading the page again', again.side === 'Both' && WAITS.test(again.text), again.text);
  const f = await t.friend('both'); t.check("the invite on a friend's computer: AppleSkin is in the download", f.code === 0 && Object.keys(f.mods).filter((x) => re.test(x)).length === 1, [f.code, Object.keys(f.mods)]);
  const u = await t.update(); if (u.state === 'running') await t.stop(); const end = await look(); await t.shot('4-updated'); t.check('Update now: AppleSkin is installed', u.ok && here().length === 1, [u.message, here()]); t.check('and still says Both', end.side === 'Both' && !WAITS.test(end.text), end.text);
});
