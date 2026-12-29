// 1302 (#676): a server from an older pack gave up over a mod of my own; Remove, then the pack's newer version: it starts. After Stop, and with hours that are over: it stays off.
const { test, madeMod, mods, sleep, flat } = require('./lib.js');
// (the pack: Standard Fabric Server, v6 to v7, both for 26.1.2; its v4 can't start by itself, two mods are missing in it)
test(1302, async (t) => {
  await t.slot();
  for (const [how, name] of [['starts', 'Test 1302'], ['stop', 'Test 1302 stop'], ['hours', 'Test 1302 hours']]) {
    const tag = { starts: 'Update the pack at once', stop: 'Stop before it', hours: 'with hours that are over' }[how];
    const sid = await t.make(name, 'fabric', '26.1.2', { modpack_version: 'zljgQcoy' }); await t.autoUpdate(false);
    const jar = 'my-crashing-mod.jar', said = await t.local([await madeMod(jar, { id: 'mycrashingmod', name: 'My Crashing Mod', do: 'tick-throw', say: 'My Crashing Mod stopped here on purpose', when: 'crash-now' }, '1302')]); t.check(`${tag}: my own mod is in`, Object.keys(mods(sid)).includes(jar), said);
    const from = (await t.events()).length; let r = await t.start(); t.check(`${tag}: it runs at first, with the pack's older version`, r.state === 'running', r.message); if (r.state !== 'running') continue;
    const stopFeeding = t.feed('crash-now'); let gave; try { gave = await t.givesUp(from, 1500); } finally { stopFeeding(); }
    t.check(`${tag}: it crashed until it isn't restarted any more`, /not restarting/i.test(gave), gave); await t.shot(how + '-1-gave-up'); const b = await t.problemButtons(), box = await t.problem(); t.check(`${tag}: the Dashboard names my mod`, /My Crashing Mod/i.test(box.split('What Minecraft said')[0]), box);
    const re = /^(Remove|Switch) .*My Crashing Mod/i; t.check(`${tag}: with a button that takes it off`, b.some((x) => re.test(x)), b); const q = await t.ask(re, /^(Remove|Switch off)$/); t.fact(`${tag}: pressed`, [q.label, q.said]);
    if (how === 'stop') { await t.go('dashboard'); const s = t.page.locator('#btn-stop'), can = await s.isVisible() && await s.isEnabled(); t.check(`${tag}: Stop can be pressed`, can); if (can) { await s.click(); await t.maybe('Stop', 2); await sleep(2000); } }
    if (how === 'hours') { const d = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat'][(new Date().getDay() + 6) % 7]; await t.settings({ hours_on: true, hours: [`${d} 10:00-11:00`] }); await sleep(3000); t.fact('hours set, all over by now', (await t.get('/api/settings')).hours); }
    const before = Object.keys(mods(sid)), j0 = ((await t.status()).last_job || {}).finished, p = await t.pack(/v7/), j = await t.job('pack update', j0, 1200); t.fact(`${tag}: the pack's version chosen`, p.label); await t.idle(1200); await sleep(4000); await t.shot(how + '-2-updated'); const now = await t.status(), left = await t.problem(), files = Object.keys(mods(sid));
    t.check(`${tag}: the pack is updated`, j.ok && !before.some((x) => /^disableportalchecks/i.test(x)) && files.some((x) => /^disableportalchecks/i.test(x)) && files.some((x) => /^architectury.*20\.2\.19/i.test(x)), [j.message, files]);
    if (how === 'starts') { t.check(`${tag}: the server starts with the new version`, now.state === 'running', now.state); t.check(`${tag}: the message on the Dashboard is gone`, left === '', left); await t.stop(); }
    else { await sleep(25000); const st = (await t.status()).state; t.check(`${tag}: it stays off`, st === 'stopped', [now.state, st]); }
  }
  t.fact("a version that only changes the pack's settings files", 'none tried: no such version of this pack is known');
});
