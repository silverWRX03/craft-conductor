// 1277 (#646): choosing the file of an installed mod (and others by the same name) under Local files.
const { test, dl, ownMod, mods, modsDir, sha1, fs, path, FILES, flat } = require('./lib.js');
test(1277, async (t) => {
  const mc = '26.1.2'; await t.slot(); const sid = await t.make('Test 1277', 'fabric', mc, { mods: ['fabric-api', 'appleskin', 'lithium'], friends: true });
  const jar = Object.keys(mods(sid)).find((x) => /^appleskin/i.test(x)), was = mods(sid)[jar], copy = path.join(FILES, 'downloads', jar), S = () => mods(sid);
  fs.mkdirSync(path.dirname(copy), { recursive: true }); fs.copyFileSync(path.join(modsDir(sid), jar), copy);
  let m = await t.local([copy]); await t.shot('1-already'); t.check("the page says that it's on this server already", /is on this server already/.test(m), m); t.check('the file is still in the mods folder', S()[jar] === was);
  let r = await t.start(); t.check('the server starts with the mod', r.state === 'running' && /appleskin/i.test(t.serverLog()) && S()[jar] === was, r.message); await t.stop();
  await t.remove('AppleSkin', false); m = await t.local([copy]); await t.manage(); let rows = await t.rows();
  t.check('removed, then chosen again: the mod is on the list again', rows.some((x) => x.name === 'AppleSkin'), [m, rows.map((x) => x.name + ' ' + x.side)]);
  r = await t.start(); t.check('after Start its file is still in the mods folder', r.state === 'running' && S()[jar] === was, r.message); await t.stop();
  const sd = await t.side('AppleSkin', 'Players'); m = await t.local([copy]); await t.manage(); rows = await t.rows();
  r = await t.start(); t.check('moved to Players, then chosen again: after Start the server still has the mod', r.state === 'running' && S()[jar] === was, [sd.said, m, rows.map((x) => x.name + ' ' + x.side)]); await t.stop();
  const other = path.join(FILES, 'other', jar); fs.mkdirSync(path.dirname(other), { recursive: true }); fs.copyFileSync((await dl('ferrite-core', { mc })).path, other);
  m = await t.local([other]); await t.shot('2-other-file'); t.check('another mod by that very name is refused, saying to rename it first', /a mod on the list, or the modpack, has a file named .+: rename yours first/.test(m), m); t.check('the installed file is unchanged', S()[jar] === was);
  const own1 = await ownMod('my-farm-mod.jar', 'myfarmmod', '1.0.0', {}, 'v1'), own2 = await ownMod('my-farm-mod.jar', 'myfarmmod', '1.1.0', {}, 'v2');
  const a = await t.local([own1]), h1 = S()['my-farm-mod.jar'], b = await t.local([own2]), h2 = S()['my-farm-mod.jar'];
  t.check('my own file, then its newer build by the same name: the newer one is there', h1 === sha1(own1) && h2 === sha1(own2), [a, b]);
  const off = await t.press(/^my-farm-mod\.jar$/, 'Switch off'); m = await t.local([own2]); await t.shot('3-switched-off');
  t.check("switched off and chosen once more: it's there already, switched off", /is in the mods folder already, switched off/.test(m) && !S()['my-farm-mod.jar'] && S()['my-farm-mod.jar.disabled'] === sha1(own2), [off, m]);
});
