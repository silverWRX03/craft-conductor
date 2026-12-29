// 1230 (#593): saved mod lists keep each mod's side, and a modpack's mods without the one left out.
const { test, mods, sdir, sha1, fs, path, flat, sleep, run, py, HOME, PY, HELP, log } = require('./lib.js');
const { spawn } = require('node:child_process');
test(1230, async (t) => {
  await t.slot(); const mc = '26.1.2'; let sid = await t.make('Test 1230', 'fabric', mc, { mods: ['fabric-api', 'appleskin', 'jade', 'lithium'], friends: true }); const out = [];
  const has = (re) => Object.keys(mods(sid)).some((x) => re.test(x)), side = async (n) => { await t.manage(); return ((await t.rows()).find((x) => x.name === n) || {}).side; }, off = async () => { if ((await t.status()).state === 'running') await t.stop(); };
  const part = async (list, how) => {
    await t.side('AppleSkin', 'Players'); await t.update(); await off(); t.check(`${list}: set to Players and updated, it comes off the server`, !has(/^appleskin/i), Object.keys(mods(sid)));
    const a = await t.switchList(list, true); await off(); let s = await side('AppleSkin'); await t.shot(how + '-switched'); t.check(`${list}: switched to and installed: on the server again, and shows Both`, has(/^appleskin/i) && s === 'Both', [a, s]);
    const b = await t.switchList('Before ' + list, true); await off(); s = await side('AppleSkin'); t.check(`Before ${list}: it's for Players again`, !has(/^appleskin/i) && s === 'Players', [b, s]); out.push(`${list}: Both, then Players again`);
  };
  await t.saveList('Farm mods'); await part('Farm mods', '1');
  // a list saved by 0.31.4: its code opens this home for a moment (from source, 127.0.0.1 only, no friends' port), saves the list, and quits
  // (on a server of its own, whose mods were never set to Players: 0.31.4 doesn't save the side, and leaves a mod that was once set to Players in friends' list, so its list can't tell the two apart)
  sid = await t.make('Test 1230 old', 'fabric', mc, { mods: ['fabric-api', 'appleskin', 'jade', 'lithium'], friends: true }); await off(); await t.kit('down');
  const e = { ...process.env, CRAFT_CONDUCTOR_HOME: HOME, APPDATA: HOME + '/_appdata', BROWSER: HELP + '/stub/stub.exe', PYTHONPATH: 'E:/craft-conductor/wt-rel0314/src' }, old = spawn(PY, [HELP + '/panel_local.py', 'start', '--no-browser', '--web-port', '30120'], { env: e, windowsHide: true, stdio: 'ignore' });
  await t.until('0.31.4 is up', async () => { await t.signIn(); return true; }, 60, 1500); const ver = (await t.get('/api/self-update', null)).version; await t.post('/api/modsets/save', { name: 'Saved by the old one' }); await t.post('/api/hub/quit', {}, null).catch(() => null); await t.until('it closed', () => old.exitCode !== null, 120); await t.panelBack();
  t.check('a list saved by 0.31.4 is there', ver === '0.31.4' && (await t.lists()).includes('Saved by the old one'), ver); await part('Saved by the old one', '2');
  // ---- a server made from a Modrinth pack, without one of its mods
  sid = await t.make('Test 1230 pack', 'fabric', mc, { modpack_version: 'SsGwu6o9', modpack_exclude: ['mods/AchievementOptimizer-fabric-26.1.2-2.1.2.jar'] }, 1); const was = mods(sid); t.check("made from the pack without AchievementOptimizer", !has(/^achievementoptimizer/i) && has(/fix-mc-stats/i), Object.keys(was));
  await t.saveList('The pack'); await t.remove('FerriteCore'); await t.download(['AppleSkin']); await t.update(); await off(); await t.saveList('Another list'); t.check('the other list differs', has(/^appleskin/i) && !has(/^ferritecore/i), Object.keys(mods(sid)));
  await t.switchList('The pack', true); await off(); t.check('back on The pack: the mods are the same as before, without the one removed', JSON.stringify(mods(sid)) === JSON.stringify(was), Object.keys(mods(sid)));
  await t.switchList('Another list', true); await off(); await t.switchList('The pack', true); await off(); t.check('to the other list and back once more: the same', JSON.stringify(mods(sid)) === JSON.stringify(was), Object.keys(mods(sid))); await t.shot('3-pack');
  await t.go('updates'); await t.page.getByRole('button', { name: 'Look for a new version of the pack' }).click(); const sel = t.page.getByLabel('Version of the pack'); await sel.waitFor({ timeout: 60000 }); await sel.selectOption({ label: (await sel.locator('option').allInnerTexts()).find((x) => /v7/.test(x)) });
  await t.page.getByRole('button', { name: 'See what changes' }).click(); const go = t.page.getByRole('button', { name: 'Update the pack' }); await go.waitFor({ timeout: 90000 }); await t.shot('4-changes'); await go.click(); await t.answer('Update the pack'); const s = await t.idle(900); await off(); const m = Object.keys(mods(sid));
  t.check('the pack is updated: what v7 dropped (Fix MC Stats) is gone, and AchievementOptimizer stays out', s.last_job.ok && !has(/fix-mc-stats/i) && !has(/^achievementoptimizer/i) && has(/^lithium-fabric-0\.24\.7/i), [s.last_job.message, m]); out.push(`pack v4 without AchievementOptimizer: the same ${Object.keys(was).length} files after two switches; v7: ${m.length} files, no fix-mc-stats, no AchievementOptimizer`);
});
