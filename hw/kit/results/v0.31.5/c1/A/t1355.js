// 1355: a pack from Modrinth that lists a resource pack and a shader, set up as a friend (Prism: a stub), then Update. The friend's downloads go through my proxy, which writes down every request.
//   With CF="search|title|version" also a pack from CurseForge (the test build only: the practice copy has no key).
const { run, slot, quiet, log, fs, A, py, TOOLS, HOME, check, verdict, has, short } = require('./lib.js'); const { Friend } = require('./friend.js');
const OUTLOG = TOOLS + '/standin.out', since = (n) => fs.readFileSync(OUTLOG, 'utf8').slice(n), size = () => fs.readFileSync(OUTLOG, 'utf8').length;
const P = require('./lib.js').ports(2);
run('1355', async (u) => {
  const used = [], ids = [];
  const one = async (L, line, folders, port) => {
    await u.fill({ name: 'Test 1355 ' + L, port }); await u.ready(); quiet(); slot.take('1355'); const { id, ...r } = await u.make(); ids.push(id); if ((await u.status(id)).state !== 'stopped') await u.stop(id); slot.free('1355'); used.push(line); check(`${L}: made`, { ok: r.ok, message: short(r.message, 200) }, (x) => x.ok === true, { ok: false, message: '' }); if (!r.ok) return;
    const c = await u.api('/api/client', { enabled: true }, id), F = new Friend('t1355-' + L.toLowerCase(), true, { HTTPS_PROXY: 'http://127.0.0.1:30112', NO_PROXY: '127.0.0.1,localhost', SSL_CERT_FILE: (TOOLS + '/certs/ca.pem').replaceAll('/', '\\') }); const result = Friend.words;
    const go = async () => { let a = await F.add(); if (a.asked) { log('asked', a.asked); await F.page.locator('.modal-backdrop button').first().click(); a = await F.add(); } return a; }, files = () => Object.fromEntries(['resourcepacks', 'shaderpacks', 'mods'].map((d) => [d, F.files(d)])), names = (x) => Object.fromEntries(Object.entries(x).map(([d, l]) => [d, d === 'mods' ? l.length : l.map((f) => f.file)]));
    const loads = (t) => t.split('\n').filter((l) => /\b(ours|real) GET cdn\.modrinth\.com|tunnel (edge|mediafilez?)\.forgecdn/.test(l)).length;
    try {
      let n = size(); await F.join(c.links.local); const a = await go(); await F.shot(`t1355-${L}-friend`); const f1 = files(), d1 = loads(since(n)); check(`${L}: set up as a friend`, { ...result(a), 'files in its game folder': names(f1), 'files fetched': d1 }, (x) => /ready/i.test(x.setup) && folders.every((d) => x['files in its game folder'][d].length > 0) && x['files fetched'] > 0, { setup: 'Prism Launcher: ready', 'files in its game folder': { resourcepacks: [], shaderpacks: [], mods: 2 }, 'files fetched': 3 }); await F.quit();
      n = size(); await F.join(); await F.page.locator('ul.list li').first().getByRole('button', { name: 'Update' }).click(); await F.page.locator('.join-head h1').waitFor(); const b = await go(); await F.shot(`t1355-${L}-again`); const f2 = files(), d2 = loads(since(n)), changed = Object.keys(f1).flatMap((d) => f1[d].filter((x) => !f2[d].some((y) => y.file === x.file && y.size === x.size && y.written === x.written)).map((x) => d + '/' + x.file));
      check(`${L}: Update again`, { ...result(b), 'files in its game folder': names(f2), 'files fetched': d2, 'files written again': changed }, (x) => /ready/i.test(x.setup) && x['files fetched'] === 0 && !x['files written again'].length, { setup: 'Prism Launcher: ready', 'files in its game folder': {}, 'files fetched': 1, 'files written again': [] });
    } finally { await F.quit().catch(() => {}); }
  };
  await u.newServer(); await u.type('Fabric'); await one('Modrinth', await u.pack('cc-test looks', 'CC-Test Looks Pack', '1.0'), ['resourcepacks', 'shaderpacks'], P[0]);
  const cf = (process.env.CF || '').split('|'); if (cf[0]) { await u.newServer(); await u.type(cf[3] || 'Fabric'); await one('CurseForge', await u.pack(cf[0], cf[1], cf[2], 'curseforge'), ['resourcepacks'], P[1]); }
  verdict(1355, `${used.map((x) => `"${x}"`).join(' and ')}: the first is my own pack through the stand-in for Modrinth, with a real resource pack and a real shader listed; the friend is the same program with folders of its own and a stub in the place of Prism, its downloads counted by a proxy`, cf[0] ? '' : 'the pack from CurseForge', 't1355.js, t1355-*.png'); for (const id of ids) await u.remove(id);
});
