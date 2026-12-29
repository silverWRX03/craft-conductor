// 1270 (#641): the same own file twice in the folder, on and switched off; also on a plugin server (Paper).
const { test, ownMod, mods, modsDir, fs, path, py, FILES, flat } = require('./lib.js');
test(1270, async (t) => {
  await t.slot(); const out = [];
  for (const [loader, word] of [['fabric', 'mods'], ['paper', 'plugins']]) {
    const sid = await t.make('Test 1270 ' + loader, loader, '26.1.2', { mods: [] }, loader === 'fabric' ? 0 : 1), dir = word === 'mods' ? modsDir(sid) : modsDir(sid).replace(/mods$/, 'plugins'), name = 'my-own-file.jar', N = new RegExp('^' + name + '$');
    const a = await ownMod('a.jar', 'myownfile', '1.0.0'), b = await ownMod('b.jar', 'myownfile', '2.0.0'), { sha1, folder } = require('./lib.js');
    fs.mkdirSync(dir, { recursive: true }); fs.copyFileSync(a, path.join(dir, name)); const off = await t.press(N, 'Switch off');
    t.check(`${loader}: switched off on the page`, /switched off/.test(off) && fs.existsSync(path.join(dir, name + '.disabled')), off);
    fs.copyFileSync(b, path.join(dir, name)); await t.manage(); const rows = (await t.rows()).filter((x) => x.name === name); await t.shot(loader + '-1-twice');
    t.check(`${loader}: listed twice, one with the tag off`, rows.length === 2 && rows.filter((x) => x.tags.includes('off')).length === 1, rows.map((x) => x.text));
    const on = rows.findIndex((x) => !x.tags.includes('off')), other = 1 - on, WANT = new RegExp(`is in the ${word} folder twice, on and switched off: remove or rename one of the two first`);
    const m1 = await t.press(N, 'Switch off', on), m2 = await t.press(N, 'Switch on', other); await t.shot(loader + '-2-message');
    t.check(`${loader}: Switch off says it's twice in the ${word} folder`, WANT.test(m1), m1); t.check(`${loader}: Switch on says so too`, WANT.test(m2), m2);
    let f = folder(dir); t.check(`${loader}: both files are still there, unchanged`, f[name] === sha1(b) && f[name + '.disabled'] === sha1(a), Object.keys(f));
    await t.manage(); const from = t.since(); await t.row(N, other).getByRole('button', { name: 'Remove', exact: true }).click(); await t.answer('Remove'); await new Promise((r) => setTimeout(r, 1500)); f = folder(dir);
    t.check(`${loader}: Remove on the one that's off takes only that one`, f[name] === sha1(b) && !f[name + '.disabled'], [t.said(from), Object.keys(f)]);
    const o1 = await t.press(N, 'Switch off'), mid = folder(dir), o2 = await t.press(N, 'Switch on'), end = folder(dir);
    t.check(`${loader}: the other can be switched off and on again`, !!mid[name + '.disabled'] && !mid[name] && end[name] === sha1(b), [o1, o2]); out.push(`${loader}: "${flat(m1)}"`);
  }
});
