// 1288 (#660): the running server's Java ended and a much older build put over the mod's file; Remove, then Update instead of Start; again with Stop first.
const { test, dl, mods, modsDir, sha1, fs, path, sleep, log, flat } = require('./lib.js');
test(1288, async (t) => {
  const mc = '26.1.2', olds = { AppleSkin: await dl('appleskin', { mc: '1.16.5' }) };
  await t.slot();
  // (AppleSkin both times: Fabric takes FerriteCore's build for 1.16.5 on any newer Minecraft, and the server just runs with it)
  for (const [name, stopFirst] of [['AppleSkin', false], ['AppleSkin', true]]) {
    const tag = stopFirst ? 'second round, Stop before Update' : 'first round';
    // (a server of its own for each round: crashes count for ten minutes, so the first round's would let it give up at once in the second, without a restart that names the mod)
    const sid = await t.make(stopFirst ? 'Test 1288 stop' : 'Test 1288', 'fabric', mc, { mods: ['fabric-api', 'appleskin', 'ferrite-core'] }); const r = await t.start(); t.check(`${tag}: it runs with ${name}`, r.state === 'running', r.message); if (r.state !== 'running') return;
    const jar = Object.keys(mods(sid)).find((x) => x.toLowerCase().startsWith(name.toLowerCase())), file = path.join(modsDir(sid), jar), from = (await t.events()).length, pid = (await t.javas())[0]; await t.go('dashboard');
    log('ended its Java:', await t.killJava(pid)); let put = false; for (let i = 0; i < 40 && !put; i++) { try { fs.copyFileSync(olds[name].path, file); put = true; } catch { await sleep(100); } } const h = sha1(file);
    t.check(`${tag}: the old build is over the mod's file, under its name`, put && h === sha1(olds[name].path), [jar, path.basename(olds[name].path)]);
    const said = await t.givesUp(from); await t.go('dashboard'); await t.shot((stopFirst ? 'stop' : 'update') + '-1-gave-up'); const box = await t.problem(), b = await t.problemButtons();
    t.check(`${tag}: it says that it's not restarting it any more`, /not restarting/i.test(said), said); t.check(`${tag}: the Dashboard names the mod and has its Remove button`, new RegExp(name, 'i').test(box.split('What Minecraft said')[0]) && b.includes('Remove ' + name), [box, b]);
    const q = await t.ask(new RegExp('^Remove ' + name), 'Remove'); let state = (await t.status()).state; t.fact(`${tag}: after Remove`, [state, q.said]);
    if (stopFirst) { const s = t.page.locator('#btn-stop'), can = await s.isVisible() && await s.isEnabled(); t.check(`${tag}: Stop can be pressed`, can, state); if (can) { await s.click(); await t.maybe('Stop', 2); await sleep(2000); await t.idle(120); } }
    const u = await t.update(); state = (await t.status()).state; await t.shot((stopFirst ? 'stop' : 'update') + '-2-updated'); const now = Object.keys(mods(sid)), left = await t.problem();
    t.check(`${tag}: the update goes in`, u.applied && u.ok, u.message); t.check(`${tag}: the mod's file is gone`, !now.includes(jar), now);
    if (stopFirst) { await sleep(20000); state = (await t.status()).state; t.check(`${tag}: the server stays off`, state === 'stopped', state); }
    else { t.check(`${tag}: the server starts`, state === 'running', state); t.check(`${tag}: the message on the Dashboard is gone`, left === '', left); await t.stop(); }
  }
});
