// 1266 (#634): files of my own while an update brings one of the same name, and while an update is cut off.
const { test, dl, ownMod, mods, modsDir, sha1, fs, path, flat, sleep, log } = require('./lib.js');
test(1266, async (t) => {
  const mc = '26.1.2', now = await dl('lithium', { mc }), old = await dl('lithium', { mc, nth: 1 }), key = 'modrinth:' + now.project;
  await t.slot(); const sid = await t.make('Test 1266', 'fabric', mc, { mods: ['fabric-api', 'lithium', 'ferrite-core'], pins: { [key]: { version: old.id, minecraft: mc } } });
  await t.post('/api/mods/pin', { key, version: null }); const own = await ownMod(now.filename, 'myfarmmod', '1.0.0', {}, 'same-name'), h = sha1(own);
  fs.copyFileSync(own, path.join(modsDir(sid), now.filename)); const u = await t.update(); await t.shot('1-update'); let m = mods(sid);
  const kept = Object.keys(m).find((x) => m[x] === h) || ''; t.check('the update works', u.ok && m[now.filename] === sha1(now.path), [u.message, Object.keys(m)]);
  t.check("its message names my file, now with (2), as having the update's file name, kept but switched off", /\(2\)/.test(u.message) && /Same file name as the update's, so kept but switched off/.test(u.message), u.message);
  await t.manage(); let rows = await t.rows(); await t.shot('2-off'); t.check('the Mods page has it switched off', /\(2\).*\.disabled$/.test(kept) && rows.some((x) => /\(2\)/.test(x.name) && x.tags.includes('off')), [kept, rows.map((x) => x.name + ' [' + x.tags + ']')]);
  if ((await t.status()).state === 'running') await t.stop();
  await t.version('Lithium', old.number); const was = mods(sid); await t.update({ wait: false });
  const pid = await t.until("the update's own start", async () => (await t.javas())[0], 240, 400); await sleep(2000); await t.kit('kill'); log('ended its Java:', (await t.javas()).includes(pid) ? await t.killJava(pid) : 'it had ended');
  const second = await ownMod('my-second-mod.jar', 'mysecondmod', '1.0.0'), h2 = sha1(second); fs.copyFileSync(second, path.join(modsDir(sid), 'my-second-mod.jar'));
  const from = t.since(); await t.panelBack(); await sleep(6000); await t.go('dashboard'); await t.shot('3-back'); const words = t.said(from) + '\n' + (await t.events()).join('\n'); m = mods(sid);
  t.check('opened again, it says the backup was put back', /was interrupted, so the backup .* was put back/.test(words), words.split('\n').filter((x) => /interrupt|backup|Added since/.test(x)).join(' | ').slice(0, 900));
  t.check('and names that file as added since the update began, kept but switched off', /Added since the update began, so kept but switched off: .*my-second-mod\.jar/.test(words)); t.check('the page itself shows both', /interrupted/.test(t.said(from)) && /my-second-mod/.test(t.said(from)), t.said(from));
  t.check('the other files are as they were before the update, the new one is switched off', m['my-second-mod.jar.disabled'] === h2 && Object.keys(was).every((x) => m[x] === was[x]), Object.keys(m));
  await t.press(/\(2\)/, 'Switch on'); await t.press(/^my-second-mod\.jar$/, 'Switch on'); const r = await t.start(), lg = t.serverLog(); t.check('both switched on: the server starts and they load', r.state === 'running' && /myfarmmod/.test(lg) && /mysecondmod/.test(lg), r.message); await t.stop();
});
