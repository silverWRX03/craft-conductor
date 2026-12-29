// 1237: my own pack 1.0 (Fabric 26.1.2) without one of its mods (Lithium), a config line changed, exported, imported and updated to its newest, 1.1 (26.2), which has no Krypton and no Clumps any more. Then with an export made by the released 0.31.4.
//   node t1237.js        both; node t1237.js 5 | 4   one of them. 0.31.4 runs in the same home (its program file: release-0.31.4\, it has its own firewall rule).
const { run, slot, quiet, log, fs, check, verdict, panel, open, ROOT, has, short } = require('./lib.js');
const CFG = 'config/cc-left.toml', which = process.argv[2] || '54', OLD = ROOT + '/release-0.31.4/craft-conductor-windows-x64.exe'; let line = '', changed = '';
const jars = (u, id) => fs.readdirSync(u.server(id) + '/mods').filter((x) => x.endsWith('.jar')).sort(), like = (list, re) => list.filter((x) => re.test(x));
async function makeAndExport(u, L, port) {
  await u.newServer(); await u.type('Fabric'); line = await u.pack('cc-test left', 'CC-Test Left Out Pack', '1.0'); await u.unmod('Lithium'); await u.fill({ name: 'Test 1237 ' + L, port }); await u.shot(`t1237-${L}-form`);
  await u.ready(); quiet(); slot.take('1237'); const { id, ...r } = await u.make(); await u.only(id); if ((await u.status(id)).state !== 'stopped') await u.stop(id); slot.free('1237'); const have = r.ok ? jars(u, id) : []; check(`${L}: made without Lithium`, { ok: r.ok, message: short(r.message, 200), jars: have.length, lithium: like(have, /lithium/i) }, (x) => x.ok === true && x.jars === 4 && !x.lithium.length, { ok: true, message: '', jars: 5, lithium: ['lithium.jar'] }); if (!r.ok) throw new Error(r.message);
  const f = u.server(id) + '/' + CFG, lines = fs.readFileSync(f, 'utf8').split('\n'), at = lines.findIndex((l) => /^\s*\w+ = (true|false)\s*$/.test(l)), was = lines[at].trim(); lines[at] = lines[at].replace(/true|false/, (x) => x === 'true' ? 'false' : 'true'); changed = `${was} -> ${lines[at].trim()}`; fs.writeFileSync(f, lines.join('\n'));
  return { id, zip: await u.exportServer(id), text: lines.join('\n') };
}
async function importAndUpdate(u, L, a) {
  const id = await u.importServer(a.zip), before = jars(u, id); quiet(); slot.take('1237'); const r = await u.updatePack(id, '', `t1237-${L}`), on = await u.only(id), bell = (await u.said()).bell[0] || ''; if ((await u.status(id)).state !== 'stopped') await u.stop(id); slot.free('1237'); const now = jars(u, id), mp = await u.api('/api/modpack', undefined, id);
  check(`${L}: imported, then updated`, { export: a.zip, ok: r.ok, 'the pack now': mp.pack && mp.pack.name, 'Minecraft listened on': on, message: short(r.message, 400) }, (x) => x.ok === true && has(x['the pack now'], '1.1'), { ok: true, 'the pack now': 'CC-Test Left Out Pack 1.0' });
  check(`${L}: Lithium (left out), Krypton and Clumps (1.1 doesn't have them), before and after`, { before: like(before, /lithium|krypton|clumps/i), after: like(now, /lithium|krypton|clumps/i), jars: now.length }, (x) => x.before.length === 2 && !x.after.length && x.jars === 2, { before: ['Krypton', 'Clumps'], after: ['Krypton'], jars: 3 });
  check(`${L}: my config file, byte for byte`, { 'as I changed it': fs.existsSync(u.server(id) + '/' + CFG) && fs.readFileSync(u.server(id) + '/' + CFG, 'utf8') === a.text }, (x) => x['as I changed it'], { 'as I changed it': false }); check(`${L}: the message's words on it`, (bell + '\n' + r.message).split('\n').filter((x) => /cc-left|config/i.test(x)), (x) => x.some((l) => has(l, 'cc-left.toml')), ['Its config files are updated too']); await u.remove(id);
}
// (on another computer, GitHub's: the released 0.31.4 from this project's own release page, its checksum looked at)
async function old() {
  if (fs.existsSync(OLD)) return; const repo = process.env.GITHUB_REPOSITORY; if (!repo) throw new Error('no 0.31.4 at ' + OLD); const r = await fetch(`https://github.com/${repo}/releases/download/v0.31.4/craft-conductor-windows-x64.exe`); if (!r.ok) throw new Error('0.31.4: ' + r.status);
  const d = Buffer.from(await r.arrayBuffer()), sum = require('node:crypto').createHash('sha256').update(d).digest('hex'); if (sum !== 'fa7e7a7b2c3f110e82d0da858df707e3dd1dd3f9bd8876cc482eb0040fff3d72') throw new Error('0.31.4: another checksum, ' + sum); fs.mkdirSync(ROOT + '/release-0.31.4', { recursive: true }); fs.writeFileSync(OLD, d); log('0.31.4 downloaded,', d.length, 'bytes');
}
const P = require('./lib.js').ports(2);
run('1237', async (u) => {
  if (which.includes('4')) await old();
  let v = u, files = '';
  if (which.includes('5')) { const a = await makeAndExport(v, 'this build', P[0]); await importAndUpdate(v, 'this build', a); await v.remove(a.id); }
  if (which.includes('4')) {
    await v.browser.close(); panel.down(); process.env.CC_EXE = OLD; let b; await panel.up();
    try { v = await open(); await v.go('#servers'); check('0.31.4: what the page says it is', (/v0\.\d+\.\d+[^\s]*/.exec(await v.text('body')) || [''])[0], (x) => x === 'v0.31.4', 'v0.31.5'); await v.shot('t1237-v4-program'); b = await makeAndExport(v, '0.31.4', P[1]); } finally { await v.close().catch(() => {}); panel.down(); delete process.env.CC_EXE; await panel.up(); }
    v = await open(); try { await importAndUpdate(v, '0.31.4\'s export', b); await v.remove(b.id); } finally { await v.close().catch(() => {}); }
  }
  verdict(1237, `own pack "${line}" and its newest version, 1.1, through the stand-in for Modrinth, with real mods' files from Modrinth; ${CFG}: ${changed}; imported on this computer; the released program 0.31.4 in the same home for the second export`, which === '54' ? '' : 'only one of the two exports was tried', 't1237.js, t1237-*.png');
});
