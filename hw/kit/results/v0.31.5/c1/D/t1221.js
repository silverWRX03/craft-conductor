// 1221: someone invited with the Java permission sees short folders on the Java page, and can choose a Java.
const d = require('./d.js'), os = require('node:os');
d.main(async () => {
  // (Minecraft 1.21.8 needs Java 21, which this computer has. Its settings get two entries for the time of the test: a Java in the user's folder and one in the server's folder, neither of which exists.)
  const sid = await d.make('Test 1381 old', 2, { minecraft: '1.21.8' }), me = os.userInfo().username; await d.forget('Jana'); await d.stop(sid); await d.api.post('/api/java/use', { version: 'shared' }, sid); await d.api.post('/api/java/use', { version: 'auto' }, sid); d.kit('down', 'D');
  const kept = d.fs.readFileSync(d.toml(sid), 'utf8').split(/\r?\n/).filter((l) => !/test-java-1221/.test(l)).join('\n'), at = /^\[java\.versions\]$/m, two = `17 = ${JSON.stringify(d.path.win32.join(os.homedir(), 'test-java-1221', 'bin', 'java.exe'))}\n8 = ${JSON.stringify(d.path.win32.join(d.path.win32.normalize(d.dir(sid)), 'test-java-1221', 'bin', 'java.exe'))}`;
  d.fs.writeFileSync(d.toml(sid), at.test(kept) ? kept.replace(at, `[java.versions]\n${two}`) : `${kept.trimEnd()}\n\n[java.versions]\n${two}\n`); d.up();
  try {
  const owner = await d.open(); const url = await d.invite(owner, 'Jana', { [sid]: { role: 'Viewer', caps: ['Change Java, memory and launch settings'] } });
  const p = await d.accept(url, 'jana'); await d.go(p, `#s/${sid}/java`); await p.waitForTimeout(1500);
  const press = p.locator('#main').getByRole('button', { name: 'Look again' }); if (await press.count()) { await press.click(); await p.waitForTimeout(6000); }
  const t = await d.text(p), html = await p.content(), codes = await p.locator('#main code').allInnerTexts();
  d.log('their folders:', codes); await d.shot(p, '1221-invited', true);
  const own = codes.filter((c) => /[\\/]/.test(c));
  d.ok('some folders are listed', own.length > 1);
  d.ok("a folder in the user's folder starts with ~, the server's with [server folder]", own.some((c) => /^~[\\/]test-java-1221/.test(c)) && own.some((c) => /^\[server folder\][\\/]test-java-1221/.test(c)), own.filter((c) => /^~|^\[server/.test(c)).join(' | '));
  d.ok("the Windows user name isn't on the page", !html.toLowerCase().includes(me.toLowerCase()));
  const raw = await p.evaluate((s) => fetch(`/api/servers/${s}/java`, { headers: { 'X-CRAFT-CONDUCTOR': '1' } }).then((r) => r.text()), sid);
  d.ok('nor in what the panel sends', !raw.toLowerCase().includes(me.toLowerCase()));
  // (1452: no names of servers this person wasn't invited to, of this home or another on this computer that uses the same Java folder; the number of them is said)
  const others = d.fs.readdirSync(`${d.HOME}/.craft-conductor/java/servers`).filter((x) => x.endsWith('.json')).map((x) => JSON.parse(d.fs.readFileSync(`${d.HOME}/.craft-conductor/java/servers/${x}`, 'utf8'))).filter((u) => d.path.win32.normalize(u.root).toLowerCase() !== d.path.win32.normalize(d.dir(sid)).toLowerCase()).map((u) => u.name); d.log('others:', others.length);
  d.ok('there are other servers that use the shared Java', others.length > 1, others.length); d.ok("their names aren't on the page nor in the answer", !others.some((n) => t.includes(n) || raw.includes(n)), others.filter((n) => t.includes(n) || raw.includes(n))); d.ok('the page says how many instead', /another server|\d+ other servers/.test(t), (t.match(/.{0,60}(another server|\d+ other servers)/) || [''])[0]);
  const rows = p.locator('#main tr').filter({ has: p.getByRole('button', { name: /Use this one|Use Java/ }) });
  const n = await rows.count(); d.ok('a found Java can be chosen', n > 0, `${n} can`);
  const which = await rows.first().innerText(); d.log('choosing:', which.replace(/\s+/g, ' '));
  await rows.first().getByRole('button').click(); await d.answer(p, /^Use Java/, 2500); await p.waitForTimeout(2500);
  const said = await d.seen(p); const uses = await d.text(p); await d.shot(p, '1221-chosen', true);
  d.log('said', said, '| page:', uses.slice(0, 500));
  await d.lan(false); d.take('D-1221'); await d.start(sid); const pid = d.javaPid(sid), note = d.note(sid);
  await d.go(owner, `#s/${sid}/java`); await owner.waitForTimeout(1500); const oc = await owner.locator('#main code').allInnerTexts();
  await d.shot(owner, '1221-owner', true);
  const chosen = d.ps(`(Get-Process -Id ${pid}).Path`); d.log('runs on', chosen);
  d.ok('the chosen Java runs the server at the next start', !!chosen && !chosen.includes('.craft-conductor'), chosen.replace(new RegExp(me, 'ig'), '<me>'));
  d.ok('the owner sees full folders', oc.some((c) => /^[A-Z]:\\/i.test(c)) && !oc.some((c) => c.startsWith('~')), oc.length + ' folders');
  d.ok("(the check can see the name: it is in what the owner's page gets)", (await owner.evaluate((s) => fetch(`/api/servers/${s}/java`, { headers: { 'X-CRAFT-CONDUCTOR': '1' } }).then((r) => r.text()), sid)).toLowerCase().includes(me.toLowerCase()));
  await d.stop(sid); d.free('D-1221');
  d.result(1221, `Invited someone with Viewer + the Java permission on one server on the People page, signed in as them in a second browser. Their Java page lists ${own.length} folders, e.g. ${own.filter((c) => /^~|^\[/.test(c)).slice(0, 2).join(', ')}; the Windows user name is neither on the page nor in the panel's answer. Chose "${which.replace(/\s+/g, ' ').slice(0, 60)}": ${said.join(' / ')}; the next start ran on it. The owner's page shows full folders.`, { files: 't1221.js, shots/1221-invited.png, 1221-chosen.png, 1221-owner.png' });
  } finally { if ((await d.status(sid)).state !== 'stopped') { await d.stop(sid); d.free('D-1221'); } d.kit('down', 'D'); d.fs.writeFileSync(d.toml(sid), d.fs.readFileSync(d.toml(sid), 'utf8').split(/\r?\n/).filter((l) => !/test-java-1221/.test(l)).join('\n')); d.up(); }
});
