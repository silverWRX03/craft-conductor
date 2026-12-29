// 1466: files of your own on Fabric 1.18.2: Roughly Enough Items, which doesn't work with a Cloth Config before 6.2, beside AppleSkin, which has 6.0.42 inside it. With Cloth Config 6.2.62 as a
// file the server is made and starts; with 6.0.42 as the file, setup stops. The files are the real ones, each checked by its hash. (These builds of Roughly Enough Items, Architectury and Cloth Config 6.0.42 aren't on Modrinth: from their maker's own site)
const { run, slot, quiet, log, check, verdict, has, short, fs, OUT } = require('./lib.js'); const crypto = require('node:crypto');
const P = require('./lib.js').ports(2), M = 'https://cdn.modrinth.com/data', S = 'https://maven.shedaniel.me/me/shedaniel';
const F = {
  api: ['fabric-api-0.51.1+1.18.2.jar', 'fe3c0fcd92a46632a69e5d17cc0f2b7a37c877f4', `${M}/P7dR8mSH/versions/0.51.1%2B1.18.2/fabric-api-0.51.1%2B1.18.2.jar`],
  arch: ['architectury-4.4.58.jar', '9b9bf34372c7972bc0d65bc64bd612b608ed0216', 'https://maven.architectury.dev/dev/architectury/architectury-fabric/4.4.58/architectury-fabric-4.4.58.jar'],
  apple: ['appleskin-fabric-mc1.18.2-2.4.0.jar', '07cc0f6d00b184bef9c4390682c098d5ca52e67d', `${M}/EsAfCjCV/versions/fabric-mc1.18.2-2.4.0/appleskin-fabric-mc1.18.2-2.4.0.jar`],
  rei: ['RoughlyEnoughItems-8.1.457.jar', '5ff5ebb1de3f87e5321d748c102dd6a542032796', `${S}/RoughlyEnoughItems-fabric/8.1.457/RoughlyEnoughItems-fabric-8.1.457.jar`],
  cloth: ['cloth-config-fabric-6.2.62.jar', 'bc0f07805823fdab5c7376d8d2b314c1b109d402', `${M}/9s6osm5g/versions/6.2.62/cloth-config-fabric-6.2.62.jar`],
  old: ['cloth-config-fabric-6.0.42.jar', 'b49e4fc3497cb80c632b294fdcb455605ed79b58', `${S}/cloth/cloth-config-fabric/6.0.42/cloth-config-fabric-6.0.42.jar`],
};
const sha = (d) => crypto.createHash('sha1').update(d).digest('hex'), DIR = OUT + '/t1466-files';
const file = async (k) => { const [name, want, url] = F[k], f = `${DIR}/${name}`; if (fs.existsSync(f) && sha(fs.readFileSync(f)) === want) return f; fs.mkdirSync(DIR, { recursive: true }); const r = await fetch(url, { headers: { 'User-Agent': 'mod-test-script/1.0' } }); if (!r.ok) throw new Error(`${name}: HTTP ${r.status}`); const d = Buffer.from(await r.arrayBuffer()); if (sha(d) !== want) throw new Error(`${name}: not the file it should be`); fs.writeFileSync(f, d); return f; };
run('1466', async (u) => {
  const got = {}; for (const k of Object.keys(F)) got[k] = await file(k); const ids = [];
  const make = async (cloth, name, port, shot) => { await u.newServer(); await u.type('Fabric'); await u.version('1.18.2'); await u.localMod(...['api', 'arch', 'apple', cloth, 'rei'].map((k) => got[k])); await u.fill({ name, port }); await u.shot(shot + '-setup', u.page, true); await u.ready(); quiet(); slot.take('1466'); const { id, ...r } = await u.make(); ids.push(id); await u.settle(); await u.shot(shot); return { id, r }; };
  const jars = (id) => { const d = u.server(id) + '/mods'; return fs.existsSync(d) ? fs.readdirSync(d).filter((x) => x.endsWith('.jar')).sort() : []; };
  const a = await make('cloth', 'Test 1466', P[0], 't1466-6.2.62'), s = a.r.ok ? await u.running(a.id) : {}, l = u.server(a.id) + '/logs/latest.log', loaded = a.r.ok && fs.existsSync(l) ? fs.readFileSync(l, 'utf8').split(/\r?\n/).map((x) => x.trim()).filter((x) => /^- (cloth-config|roughlyenoughitems|appleskin|architectury) /.test(x)) : []; if (a.r.ok) await u.stop(a.id); slot.free('1466');
  check('Cloth Config 6.2.62 as a file: setup', { ok: a.r.ok, message: short(a.r.message, 300), files: jars(a.id) }, (x) => x.ok === true && has(x.message, 'your server is ready') && x.files.length === 5, { ok: false, message: "the mods wouldn't start together: Roughly Enough Items 8.1.457 doesn't work with Cloth Config v6 6.0.42.", files: [] });
  check('... started, and what Fabric says it loaded', { state: s.state || 'not started', loaded }, (x) => x.state === 'running' && x.loaded.some((y) => y.startsWith('- cloth-config 6.2.62')) && x.loaded.some((y) => y.startsWith('- roughlyenoughitems 8.1.457')), { state: 'running', loaded: ['- cloth-config 6.0.42 via appleskin'] });
  const b = await make('old', 'Test 1466 b', P[1], 't1466-6.0.42'); if (b.r.ok) await u.stop(b.id); slot.free('1466'); const box = b.r.ok ? 'no box: the server was made' : await u.failBox();
  check('Cloth Config 6.0.42 as the file: setup, and what the page says', { ok: b.r.ok, page: short(box, 500) }, (x) => x.ok === false && /Roughly Enough Items 8\.1\.457 doesn't work with Cloth Config\b[^.]*6\.0\.42/i.test(x.page.replace(/’/g, "'")), { ok: false, page: "Setup didn't finish: Cloth Config is missing" });
  verdict(1466, 'the real files as files of my own, by their hashes: Fabric API, AppleSkin and Cloth Config 6.2.62 from Modrinth, Architectury, Roughly Enough Items and Cloth Config 6.0.42 from their maker\'s site', '', 't1466.js, t1466-*.png'); for (const id of ids) await u.remove(id);
});
