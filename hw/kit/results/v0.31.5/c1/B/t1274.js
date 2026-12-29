// 1274 (#644): an update cut off whose backup is gone; and a pack's update cut off while its Minecraft goes on.
const { test, dl, mods, modsDir, sdir, fs, path, flat, sleep, log } = require('./lib.js');
test(1274, async (t) => {
  const mc = '26.1.2', v = [0, 1, 2].map((nth) => dl('lithium', { mc, nth })), [now, old, third] = await Promise.all(v), key = 'modrinth:' + now.project, out = [];
  await t.slot(); let sid = await t.make('Test 1274', 'fabric', mc, { mods: ['fabric-api', 'lithium', 'ferrite-core'], pins: { [key]: { version: old.id, minecraft: mc } } });
  await t.post('/api/mods/pin', { key, version: null }); await t.autoUpdate(false); const lith = () => Object.keys(mods(sid)).filter((x) => /^lithium/i.test(x));
  const cut = async (java) => { const pid = await t.until("the update's own start", async () => (await t.javas())[0], 300, 400); await sleep(2000); await t.kit('kill'); if (java && (await t.javas()).includes(pid)) log('ended its Java:', await t.killJava(pid)); return pid; };
  await t.update({ wait: false }); await cut(true);
  const dir = sdir(sid, 'backups'), b = fs.readdirSync(dir).filter((x) => /before-mod-updates.*\.tar\.gz$/.test(x)).sort().pop(); t.check('the newest backup is named before-mod-updates', !!b && fs.readdirSync(dir).filter((x) => /\.tar\.gz$/.test(x)).sort().pop() === b, b); fs.unlinkSync(path.join(dir, b));
  let from = t.since(); await t.panelBack(); await sleep(5000); let r = await t.start(); await t.shot('1-gone'); let words = [t.said(from), r.message, ...(await t.events())].join('\n');
  t.check('it says the update was interrupted and its backup is gone', /was interrupted and its backup .* is gone/.test(words), words.split('\n').filter((x) => /interrupt/.test(x)).join(' | ').slice(0, 700)); if (r.state === 'running') await t.stop();
  const pick = await t.version('Lithium', third.number), u = await t.update(); t.check('another version picked, then the update: only that version of the mod is there', u.ok && lith().length === 1 && lith()[0] === third.filename, [pick.picked, u.message, lith()]);
  if (u.state !== 'running') r = await t.start(); t.check('the server starts', (await t.status()).state === 'running'); await t.stop(); out.push(`cut off at ${now.number} without its backup, then ${third.number}: ${lith()}`);
  // ---- the modpack's part
  sid = await t.make('Test 1274 pack', 'fabric', mc, { modpack_version: 'zljgQcoy', friends: true }, 1); await t.go('updates'); await t.page.getByRole('button', { name: 'Look for a new version of the pack' }).click();
  const sel = t.page.getByLabel('Version of the pack'); await sel.waitFor({ timeout: 60000 }); const label = (await sel.locator('option').allInnerTexts()).find((x) => /v7/.test(x)); await sel.selectOption({ label }); await t.page.getByRole('button', { name: 'See what changes' }).click();
  await t.page.getByRole('button', { name: 'Update the pack' }).click({ timeout: 90000 }); await t.answer('Update the pack'); const pid = await cut(false);
  from = t.since(); await t.panelBack(); await sleep(4000); let p = await t.problem(); await t.shot('2-left-running'); t.check('opened again: the server is still running from before', (await t.status()).state === 'still running' && (await t.javas()).includes(pid), p);
  const names = async () => { await t.manage(); return (await t.rows()).map((x) => [x.name, x.side]); }, a0 = await names(), gone = a0.map(([n]) => n).find((n) => /^spark/i.test(n)) || a0[0][0];
  const listed = async () => (await t.get('/api/mods')).configured.map((x) => x.name); t.fact(`${gone} was on the mod list`, (await listed()).includes(gone));
  await t.download(['AppleSkin']); await t.remove(gone, true); const mm = await t.download(['Mod Menu'], { early: true }); t.fact('Mod Menu, only for players, added for friends', mm.said);
  await t.go('dashboard'); from = t.since(); const btn = t.page.locator('#main .problem button').filter({ hasText: /stop it|End it/ }).first(), bl = await btn.innerText(); await btn.click(); await t.maybe(/Stop|End|Save/, 3); await t.idle(300); await sleep(4000); await t.shot('3-stopped');
  words = t.said(from) + '\n' + (await t.problem()) + '\n' + (await t.events()).slice(-8).join('\n'); t.check('that Minecraft is stopped', !(await t.javas()).length && (await t.status()).state === 'stopped', bl); t.fact('said right after the stop button', words.split('\n').filter((x) => /saved the world|pack again/i.test(x)));
  const three = async (when) => { const a1 = await listed(), c1 = await t.get('/api/client'); t.check(`${when}: the three changes are still there`, a1.includes('AppleSkin') && !a1.includes(gone) && c1.mods.includes('modmenu'), [a1, c1.mods]); }; await three('after the stop');
  // (the cut-off update is put right at the next start: that's when the page says it)
  const evs = (await t.events()).length; r = await t.start(); await sleep(3000); await t.shot('4-started'); const told = [t.said(from), r.message, ...(await t.events()).slice(evs)].join('\n').split('\n').filter((x) => /pack again/i.test(x)).join(' | '); t.check('the message says to update the pack again (said with the next Start)', /update the pack again/i.test(told), told || words); await three('after that Start'); if ((await t.status()).state === 'running') await t.stop();
  out.push(`pack v6 to v7, only the panel ended: "${bl}" pressed, "${flat(t.said(from)).slice(0, 400)}"; AppleSkin added, ${gone} removed and Mod Menu for friends all kept`);
});
