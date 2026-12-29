// 1223 (#582): a mod put in by hand that needs two others; a library's file gone; Auto-update off.
const { test, dl, mods, modsDir, fs, path, flat } = require('./lib.js');
test(1223, async (t) => {
  const way = await dl('waystones', { mc: '26.3' });
  await t.slot();
  const sid = await t.make('Test 1223', 'fabric', '26.3', { mods: ['fabric-api'] });
  { const left = Object.keys(mods(sid)), st0 = (await t.status()).state; t.check('the server is stopped, without Balm and Shogi', st0 === 'stopped' && left.length > 0 && left.every((x) => !/^(balm|shogi)/.test(x)), [st0, left]); }
  fs.copyFileSync(way.path, path.join(modsDir(sid), way.filename));
  let r = await t.start(); await t.shot('1-both-named');
  t.check('A: the start fails and the Dashboard names both balm and shogi', r.state === 'stopped' && /balm/i.test(r.problem) && /shogi/i.test(r.problem), r.problem);
  const buttons = await t.problemButtons(); const p1 = await t.pressProblem(/^Add/);
  t.check('A: an Add button was there', buttons.some((x) => /^Add/i.test(x)), [buttons, p1.said]);
  r = await t.start(); let m = Object.keys(mods(sid));
  t.check('A: both are in the mods folder', m.some((x) => /^balm/i.test(x)) && m.some((x) => /^shogi/i.test(x)), m);
  t.check('A: the server runs', r.state === 'running', r.message); await t.stop();
  const balm = m.find((x) => /^balm/i.test(x)), was = mods(sid)[balm];
  fs.unlinkSync(path.join(modsDir(sid), balm));
  r = await t.start(); await t.shot('2-balm-gone');
  t.check("B: with Balm's jar deleted the Dashboard names balm", r.state === 'stopped' && /balm/i.test(r.problem), r.problem);
  const p2 = await t.pressProblem(/^Add balm/i); r = await t.start();
  t.check('B: after Add balm and Start the same jar is back', mods(sid)[balm] === was, [p2.said, Object.keys(mods(sid))]);
  t.check('B: the server runs', r.state === 'running', r.message); await t.stop();
  await t.autoUpdate(false);
  const rm = await t.remove('Shogi'); const up = await t.update(); m = Object.keys(mods(sid));
  t.check('C: Shogi was taken off on the Mods page', /Removed Shogi/.test(rm.said), rm.said);
  const shogiThere = m.some((x) => /^shogi/i.test(x));
  if ((await t.status()).state === 'running') await t.stop();
  r = await t.start(); await t.shot('3-shogi-off');
  let how;
  if (r.state === 'stopped' && /shogi/i.test(r.problem)) {
    const p3 = await t.pressProblem(/^Add shogi/i); r = await t.start(); how = 'Add shogi was offered: ' + flat(p3.said);
  } else {
    // (since #657 a removed mod that the server needs stays, so the step as written never lacks Shogi: its jar goes by hand)
    how = `the update kept it (jar there: ${shogiThere}): ` + flat(up.message || up.said); const still = `${up.message || ''}\n${up.said || ''}`; t.check('C: Shogi stays installed after the update', shogiThere, m); t.check('C: the message says that Waystones needs it, and that Shogi is still installed', /Waystones [^\n]*needs shogi/i.test(still) && /Shogi is still installed/i.test(still), still);
    if (r.state === 'running') await t.stop();
    const jar = Object.keys(mods(sid)).find((x) => /^shogi/i.test(x)); if (jar) fs.unlinkSync(path.join(modsDir(sid), jar));
    r = await t.start(); await t.shot('4-shogi-jar-gone'); const names = /shogi/i.test(r.problem), had = await t.problemButtons();
    if (r.state === 'running') how += `; its jar deleted by hand: Start ran by itself, files ${Object.keys(mods(sid)).filter((x) => /shogi/i.test(x))}`;
    else { t.check("C: with Shogi's jar deleted the Dashboard names shogi, with an Add button", names && had.some((x) => /^Add shogi/i.test(x)), [r.problem, had]); const p3 = await t.pressProblem(/^Add shogi/i); r = await t.start(); how += '; its jar deleted by hand, Add shogi pressed: ' + flat(p3.said); }
    t.check('C: Shogi is in the mods folder', Object.keys(mods(sid)).some((x) => /^shogi/i.test(x)), Object.keys(mods(sid)));
  }
  t.check('C: with Auto-update off the server runs', r.state === 'running', [how, r.message]);
  await t.stop();
});
