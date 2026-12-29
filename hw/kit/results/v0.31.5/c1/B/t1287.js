// 1287 (#659): a broken mod removed on the Dashboard, and Fabric API (needed by a mod of my own) on the Mods page, before the same start.
const { test, dl, ownBuild, mods, modsDir, sha1, fs, path, flat, log } = require('./lib.js');
test(1287, async (t) => {
  const mc = '26.1.2', third = await ownBuild((await dl('appleskin', { mc })).path, 'appleskin-my-own-build.jar'), old = await dl('lithium', { mc: '1.18.2' });
  await t.slot(); const sid = await t.make('Test 1287', 'fabric', mc, { mods: [] });
  await t.download(['Fabric API', 'Lithium', 'FerriteCore']); const loc = await t.local([third]);
  let r = await t.start(); const all = mods(sid), find = (re) => Object.keys(all).find((x) => re.test(x));
  t.check('it starts with all four', r.state === 'running' && Object.keys(all).length === 4, [loc, Object.keys(all)]); await t.stop();
  const lith = find(/^lithium/i), api = find(/^fabric-api/i); fs.copyFileSync(old.path, path.join(modsDir(sid), lith));
  r = await t.start(); await t.shot('1-named'); t.check('the Dashboard names the broken mod', r.state === 'stopped' && /lithium/i.test(r.problem.split('What Minecraft said')[0]), r.problem);
  const from = t.since(), at = t.stamp(), p = await t.pressProblem(/^Remove/, 'Remove'), rm = await t.remove('Fabric API');
  r = await t.start(); await t.shot('2-runs'); const now = mods(sid);
  t.check('the server runs', r.state === 'running', r.message);
  // "gone from the mods folder" (main agent, 12:45): no active .jar of it is left, and the file that I put there is kept as .disabled, unchanged; Start names it (#634)
  const still = Object.keys(now).filter((x) => now[x] === sha1(old.path)); t.check('no active .jar of the broken mod is left', !Object.keys(now).some((x) => /^lithium.*\.jar$/i.test(x)) && !still.some((x) => /\.jar$/i.test(x)), Object.keys(now));
  t.check('the file that I put there is kept as .disabled, with the same contents', still.length === 1 && /\.disabled$/.test(still[0]), [still, sha1(old.path)]);
  t.check('the message at Start names the kept file', still.length === 1 && r.message.includes(still[0].replace('.disabled', '')), r.message);
  t.fact("whose file the broken one was: the app's own download, then the one that I copied over it by hand, as the test says (sha1)", [all[lith], sha1(old.path)]);
  if (still.length) { t.fact('what is left of it in the mods folder', still); t.fact('the message at Start', r.message); t.fact('where the kept file is named', await t.traces(/\(2\)|kept but switched off/, from)); }
  t.check("Fabric API's file is still there", !!now[api] && now[api] === all[api], [api, now[api], all[api]]); t.check('the message says so', /Fabric API is still installed, though it's off the mod list/.test(r.message + ' ' + r.said), r.message);
  await t.stop(); await t.go('backups'); await t.shot('3-backups'); const page = await t.text(), b = (await t.backups()).map((x) => x.name);
  t.check("a backup from before the broken mod went is on the Backups page", b.some((x) => /before/i.test(x) && x > at && page.includes(x)), ['Remove was pressed at ' + at, b]);
});
