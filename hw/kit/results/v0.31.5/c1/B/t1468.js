// 1468 (#856): Mod Sets on NeoForge 26.1.2: one file with a part for Fabric, for Forge (made for older Minecraft) and for NeoForge; NeoForge only loads its own. With Fzzy Config, which it needs. From Modrinth.
const { test, mods, fs, sdir } = require('./lib.js');
test(1468, async (t) => {
  await t.slot(); const sid = await t.make('Test 1468', 'neoforge', process.env.MC1468 || '26.1.2', { mods: [] }), files = () => Object.keys(mods(sid)), source = { source: 'modrinth' };
  const a = await t.download(['Mod Sets'], source), b = await t.download(['Fzzy Config'], source); await t.manage(); const l = (await t.rows()).map((x) => ({ name: x.name, side: x.side, text: x.text }));
  t.check('Mod Sets is added', /Added 1/.test(a.said) && l.some((x) => x.name.startsWith('Mod Sets')), [a.said, l]); t.check('Fzzy Config is added', l.some((x) => x.name.startsWith('Fzzy Config')), [b.said, l]);
  const u0 = l.map((x) => x.text).join('\n'), bad0 = u0.split('\n').filter((x) => /(is made for|needs Minecraft|for Minecraft 1\.2)/i.test(x)); t.check('nothing on the Mods page says that it is made for another Minecraft version', u0.length > 20 && bad0.length === 0, [bad0, u0.slice(0, 900)]);
  const p = await t.look(), bad = p.split('\n').filter((x) => /(can't|won't|couldn't|is made for|no compatible|not found|no \w+ build|waiting for)/i.test(x)); t.check('nor does the update check', p.length > 100 && bad.length === 0, [bad, p.slice(0, 900)]);
  const u = await t.update(); t.check('the update goes in', u.applied === true && /^updated/.test(u.message), u.message); if ((await t.status()).state !== 'running') await t.start(); const s = await t.status(); t.check('the server starts', s.state === 'running', [s.state, u.message]);
  const f = files(); t.check('both are in the mods folder', f.some((x) => /mod-?sets/i.test(x)) && f.some((x) => /fzzy/i.test(x)), f);
  const seen = ['latest.log', 'debug.log'].flatMap((n) => { try { return fs.readFileSync(sdir(sid, 'server', 'logs', n), 'utf8').split(/\r?\n/); } catch { return []; } }).filter((x) => /mod_sets/i.test(x)).map((x) => x.slice(0, 220)); t.check('the log lists mod_sets among the mods it loaded', seen.length > 0, seen.slice(0, 6));
  await t.manage(); const after = (await t.rows()).map((x) => x.text).join('\n'); t.check('and nothing is said about it afterwards', !/(is made for|needs Minecraft)/i.test(after), after.slice(0, 900)); await t.stop();
});
