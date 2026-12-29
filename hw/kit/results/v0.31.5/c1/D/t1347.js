// 1347: a server's folder moved away and back keeps a person's access; a new server with the old one's name doesn't get it.
const d = require('./d.js'); const SRV = 'Old Club', NAME = 'Nora', AWAY = `${d.D}/moved`;
d.main(async () => {
  const sid = await d.make(SRV, 8); await d.stop(sid); const owner = await d.open(); await d.forget(NAME); const p = await d.accept(await d.invite(owner, NAME, { [sid]: { role: 'Moderator' } }), 'nora');
  const sees = async () => { await d.go(p, '#servers', true); await p.waitForTimeout(3500); return (await p.locator('.server-card .server-name').allInnerTexts()).map((x) => x.trim()); };
  const line = async () => { await d.go(owner, '#craft-conductor', true); await d.press(owner, 'Sign-in & security'); await d.press(owner, 'People…'); const l = owner.locator('#people li', { has: owner.locator('strong', { hasText: NAME }) }); await l.waitFor({ timeout: 10000 }); const t = (await l.locator('div.small').first().innerText()).trim(); await owner.locator('#people').getByRole('button', { name: 'Close' }).first().click(); return t; };
  const list = async () => (await d.servers()).map((s) => s.name); const closed = async (f) => { d.kit('down', 'D'); f(); d.up(); await d.sleep(2500); };
  const s1 = await sees(), l1 = await line(); await d.shot(p, '1347-1'); d.ok('they see it', s1.includes(SRV), s1); d.ok('People lists it for them', l1.includes(SRV), l1);
  d.fs.mkdirSync(AWAY, { recursive: true }); d.fs.rmSync(`${AWAY}/${sid}`, { recursive: true, force: true }); const from = d.dir(sid);
  await closed(() => d.fs.renameSync(from, `${AWAY}/${sid}`)); const o2 = await list(), s2 = await sees(); d.ok("folder away: the server isn't there", !o2.includes(SRV) && !s2.includes(SRV), { owner: o2, theirs: s2 });
  await closed(() => d.fs.renameSync(`${AWAY}/${sid}`, from)); const s3 = await sees(), o3 = await list(), l3 = await line(); await d.shot(p, '1347-back'); d.ok('folder back: they see it as before', o3.includes(SRV) && s3.includes(SRV) && l3 === l1, { theirs: s3, people: l3 });
  await closed(() => d.fs.rmSync(from, { recursive: true, force: true })); const n = await d.make(SRV, 8); const l4 = await line(), s4 = await sees(), o4 = await list(); await d.shot(p, '1347-new'); await d.shot(owner, '1347-people');
  d.ok('folder deleted by hand, a new server with that name', n === sid && o4.includes(SRV), n); d.ok('People no longer lists it for them', !l4.includes(SRV), l4); d.ok("they don't see it", !s4.includes(SRV), s4); await d.forget(NAME);
  d.result(1347, `${NAME} invited to ${SRV} as a Moderator: People says "${l1}". Folder moved away with the panel closed: not in the list. Put back: they see ${s3.join(', ')}, People "${l3}". Deleted by hand and a new ${SRV} made (folder ${n}): People "${l4}", they see ${s4.length ? s4.join(', ') : 'no server'}.`, { files: 't1347.js, shots/1347-*.png' });
});
