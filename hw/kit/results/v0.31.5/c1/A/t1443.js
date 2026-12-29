// 1443 (#805): a file of my own set to Players, a backup; then it's set to Server, another one put in the mods folder and a player on the whitelist: what the question before the roll back names, and what's there after it.
// Then the same with a server and a backup made by the released 0.31.4 in the same home: only the question, looked at with this build.
//   node t1443.js        both; node t1443.js 5 | 4   one of them
const { run, log, fs, check, verdict, panel, open, has, same, short } = require('./lib.js'); const M = require('./mods.js'), which = process.argv[2] || '54';
const ONE = 'cc-own-one-1.0.0.jar', TWO = 'cc-own-two-1.0.0.jar', WHO = 'dinnerbone', P = require('./lib.js').ports(2), mine = (l) => l.map((x) => String(x.name || x)).filter((x) => /^cc-own-/.test(x)).sort();
// where my two files are, and who's on the whitelist
const there = async (u, id) => ({ 'mods folder': mine(fs.readdirSync(u.server(id) + '/mods')), 'for players': mine((await u.api('/api/client', undefined, id)).local_mods || []), whitelist: M.listed(u, id) });
run('1443', async (u) => {
  const one = M.ownJar(ONE, 'cc-own-one', 'CC Own One'), two = M.ownJar(TWO, 'cc-own-two', 'CC Own Two'); let v = u, unseen = '';
  // ---- until the backup: Local files, Players, Back up now
  const before = async (L, id) => { fs.mkdirSync(v.server(id) + '/mods', { recursive: true }); log(await M.local(v, id, one), await M.side(v, id, ONE, 'Players')); await v.shot(`t1443-${L}-players`); const name = await M.backup(v, id), at = await there(v, id);
    check(`${L}: the server, and my file at the backup`, { state: (await v.status(id)).state, backup: name, ...at }, (x) => x.state === 'stopped' && !!x.backup && same(x['mods folder'], []) && same(x['for players'], [ONE]) && !x.whitelist.includes(WHO), { state: 'stopped', backup: 'b', 'mods folder': [ONE], 'for players': [], whitelist: [] }); return { name, at }; };
  // ---- after it: Server, the other file put in the folder, a player on the whitelist
  const change = async (L, id) => { log(await M.side(v, id, ONE, 'Server')); fs.copyFileSync(two, `${v.server(id)}/mods/${TWO}`); log(await M.whitelist(v, id, WHO)); await v.shot(`t1443-${L}-whitelist`); const now = await there(v, id);
    check(`${L}: changed since the backup`, now, (x) => same(x['mods folder'], [ONE, TWO]) && !x['for players'].length && x.whitelist.includes(WHO), { 'mods folder': [ONE], 'for players': [], whitelist: [] }); return now; };
  if (which.includes('5')) {
    const id = await M.fabric(v, 'Test 1443', P[0], '1443'), b = await before('this build', id); await change('this build', id);
    const r = await v.rollBack(id, b.name); await v.settle(); await v.shot('t1443-rolled-back'); const said = await v.said();
    check('this build: the question', short(r.asked, 900), (x) => has(x, 'roll the whole server back', ONE, TWO, 'whitelist.json') && !has(x, 'nothing but the world'), 'Roll the whole server back to 1:00 PM? Nothing but the world has changed since then; world changes since then are lost.');
    check('this build: rolled back', { ok: r.ok, message: r.message }, (x) => x.ok === true && has(x.message, 'rolled back to', b.name), { ok: false, message: 'nothing was changed' });
    check('this build: my files and the whitelist after it (at the backup: ' + JSON.stringify(b.at) + ')', await there(v, id), (x) => same(x['mods folder'], [TWO + '.disabled']) && same(x['for players'], [ONE]) && same(x.whitelist, b.at.whitelist), { 'mods folder': [TWO], 'for players': [ONE], whitelist: b.at.whitelist });
    check('this build: the message\'s line about the file that was switched off, on the page', [...said.toasts, ...said.bell].join('\n').split('\n').filter((l) => /switched off/i.test(l)), (x) => x.length > 0 && x.every((l) => has(l, TWO) && !has(l, ONE)), []);
    await M.manage(v, id); await v.shot('t1443-manage'); check('this build: both on the Mods page', (await M.rows(v)).filter((x) => /^cc-own-/.test(x.name)), (x) => x.length === 2 && x.some((y) => y.name === ONE && y.side === 'players') && x.some((y) => y.name === TWO && y.buttons.includes('Switch on')), [{ name: ONE, side: 'server', buttons: ['Switch off'] }, { name: TWO, side: 'server', buttons: ['Switch off'] }]); await v.remove(id);
  } else unseen = 'everything but the backup from 0.31.4';
  if (which.includes('4')) {
    let exe = ''; try { exe = await M.old(); } catch (e) { log(e.message); unseen = `the question with a backup from 0.31.4 (${short(e.message, 160)})`; }
    if (exe) { const was = process.env.CC_EXE; let id, b; await v.browser.close(); panel.down(); process.env.CC_EXE = exe; await panel.up();
      try { v = await open(); await v.go('#servers'); check('0.31.4: what the page says it is', (/v0\.\d+\.\d+[^\s]*/.exec(await v.text('body')) || [''])[0], (x) => x === 'v0.31.4', 'v0.31.5'); id = await M.fabric(v, 'Test 1443 b', P[1], '1443'); b = await before('0.31.4', id); }
      catch (e) { if (v.browser.isConnected()) await M.broke(v, 1443, e); throw e; }
      finally { await v.close().catch(() => {}); panel.down(); if (was === undefined) delete process.env.CC_EXE; else process.env.CC_EXE = was; await panel.up(); }
      v = await open(); try { await v.go('#servers'); check('this build again: what the page says it is', (/v0\.\d+\.\d+[^\s]*/.exec(await v.text('body')) || [''])[0], (x) => /^v0\./.test(x) && x !== 'v0.31.4', 'v0.31.4');
        check('this build again: the server that 0.31.4 made is on the list, stopped', await M.takenUp(v, id, 't1443-old-list'), (x) => x.state === 'stopped', { state: 'unavailable', 'waited (s)': 180, meanwhile: [] }); await change('0.31.4\'s backup', id);
        check('0.31.4\'s backup: the question, with this build', short(await M.question(v, id, b.name, 't1443-old-question'), 900), (x) => has(x, 'roll the whole server back') && !has(x, ONE) && !has(x, TWO) && !has(x, 'whitelist'), `Roll the whole server back to 1:00 PM? This undoes: • Your own mod files changed: ${ONE}, ${TWO} • Player lists changed: whitelist.json`); await v.remove(id); }
      catch (e) { await M.broke(v, 1443, e); throw e; } finally { await v.close().catch(() => {}); } }
  } else unseen = 'the question with a backup from 0.31.4';
  verdict(1443, `Fabric 26.1.2; two mod files of my own (only a fabric.mod.json in each), the second one copied into the mods folder by hand; ${WHO} put on the whitelist on the Players page of the stopped server${which.includes('4') && !unseen ? '; a second server made and backed up by the released program 0.31.4 in the same home' : ''}`, unseen, 't1443.js, mods.js, t1443-*.png');
});
